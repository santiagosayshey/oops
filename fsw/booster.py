"""Gen-3 reusable VTVL booster landing & Grasshopper hop controller over `fsw/pdg.py`."""

from __future__ import annotations

import itertools
import math
import time
from dataclasses import dataclass, field
from types import SimpleNamespace

import krpc

from .bodies import KSC_LANDING_ZONES, LandingPad, body_spec
from .connection import FlightContext
from .landing import wait_until_settled
from .log import get_logger, play_jingle
from .maneuver import clear_nodes, set_smart_ass
from .outcomes import BurnedOut, Failed, Ok, Outcome, Tipped
from .pdg import (
    AIM_ALT_M,
    AIM_DESCENT_MS,
    Vec3,
    adaptive_pdg_limits,
    add,
    alignment_gate,
    compute_pdg_command,
    dot,
    effective_gravity_bf,
    great_circle_distance_m,
    norm,
    scale,
    should_start_braking,
    sub,
    unit,
    vertical_pnr_time_s,
)
from .recorder import record_event, record_sample
from . import warp

log = get_logger("booster")

_MIN_PAD_PITCH_DEG = 70.0
_MIN_LIFTOFF_TWR = 1.15
_LOOP_DT_S = 0.05
_ENGINE_SETTLE_S = 0.10
_CLAMP_SPOOL_TIMEOUT_S = 3.0
_TRAJ_POLL_INTERVAL_S = 0.30
_DRAG_CREDIT_FRAC = 0.35
_DRAG_CREDIT_OPEN_FLAPS_FRAC = 0.20
_FLAP_STOW_RAMP_S = 2.5
_BOOST_MAX_TILT_DEG = 15.0
_BOOST_AOA_SPEED_MS = 60.0
_BOOST_MAX_AOA_DEG = 5.0
_BOOST_ZERO_HORIZ_DV_MS = 20.0
_BOOST_MECO_DV_MS = 1.0
_BOOST_COAST_DRAG_CAP = 1.15
_BOOST_MIN_THROTTLE = 0.75
_BOOST_ABORT_ERR_DEG = 35.0
_BRAKING_MAX_TILT_DEG = 25.0
_BRAKING_MID_TILT_DEG = 10.0
_BRAKING_MIN_TILT_DEG = 3.0
_BRAKING_TAPER_HIGH_M = 180.0
_BRAKING_TAPER_MID_M = 60.0
_BRAKING_TAPER_LOW_M = 28.0
_BRAKING_PDG_MIN_AGL_M = 60.0
_BRAKING_DAMP_HORIZ_GAIN = 0.90
_BRAKING_MIN_GIMBAL_THROTTLE = 0.15
_BRAKING_RCS_ON_ERR_DEG = 4.0
_BRAKING_RCS_OFF_ERR_DEG = 2.0
_GIMBAL_LIMIT_ASCENT = 1.0
_GIMBAL_LIMIT_BRAKING = 0.35
_GIMBAL_LIMIT_TERMINAL = 0.25
_PAD_RADAR_RADIUS_M = 45.0
_PAD_RADAR_BLEND_M = 15.0
_DIVERT_MAX_ALT_M = 2500.0
_TERMINAL_ENTRY_AGL_M = 28.0
_TERMINAL_DEAD_VERTICAL_AGL_M = 20.0
_TERMINAL_DEAD_VERTICAL_HSPD_MS = 0.25
_TERMINAL_DESCENT_GAIN = 0.14
_TERMINAL_MIN_UP_G_FRAC = 0.92
_TERMINAL_G_FLOOR_MAX_TILT_DEG = 25.0
_TERMINAL_HORIZ_GAIN = 0.75
_TERMINAL_MAX_TILT_DEG = 3.0
_AP_TIME_TO_PEAK = (1.5, 1.5, 1.5)
_AP_OVERSHOOT = (0.01, 0.01, 0.01)
_AP_MAX_ANGULAR_VEL_RAD_S = (0.25, 0.35, 0.25)
_AP_PITCH_YAW_ATTENUATION_DEG = 1.0
_AP_TARGET_SMOOTHING_S = 0.08
_ENGINE_NOZZLE_OFFSET_M = 1.50
_KERBIN_SCALE_HEIGHT_M = 5600.0
_DEFAULT_DRAG_K = 1.6e-4
_MAX_ENTRY_FLAP_SKIN_K = 2200.0
_TAIL_FIRST_ANGLES = (180.0, 180.0, 180.0, 180.0)
_BELLY_FLOP_ANGLES = (90.0, 90.0, 90.0, 180.0)
_DEFAULT_LEG_DEPLOY_ALT_M = 320.0
_LEG_DEPLOY_T_GO_S = 8.0
_MIN_LANDING_SL_TWR = 1.50
_MIN_VIABLE_SL_TWR = 1.05
_NET_DECEL_RESERVE_FRAC = 0.35
_LEAD_TIME_BASE_S = 0.45
_LEAD_TIME_MIN_S = 0.75
_LEAD_TIME_MAX_S = 1.50
_PNR_GUARD_EXTRA_S = 1.50
_PNR_PREALIGN_LEAD_S = 4.0
_LOOP_WATCHDOG_S = 0.15
_HARD_IMPACT_MIN_MS = 5.0
_HARD_IMPACT_TD_FACTOR = 2.5
_ENTRY_RCS_Q_ON_PA = 5000.0
_ENTRY_RCS_Q_OFF_PA = 6000.0
_ENTRY_RCS_ERR_ON_DEG = 5.0
_ENTRY_RCS_ERR_OFF_DEG = 3.0
_BLACKOUT_MIN_ALT_KM = 25.0
_BLACKOUT_MAX_ALT_KM = 62.0
_BLACKOUT_LOST_LINK_MAX_ALT_KM = 56.0
_BLACKOUT_MIN_SPEED_MS = 1300.0
_BLACKOUT_CLEAR_SPEED_MS = 1200.0
_BLACKOUT_PREARM_SKIN_K = 1100.0
_BLACKOUT_THERMAL_MAX_ALT_KM = 50.0
_MAX_THERMAL_PARTS = 5


# ---------------------------------------------------------------------------
# Pad Resolution & Hardware Helpers (Engines, AF-50 Flaps, ALR-50 Legs, CoM)
# ---------------------------------------------------------------------------


def resolve_landing_pad(pad: LandingPad | str) -> LandingPad:
    """Resolve a `LandingPad` instance or `KSC_LANDING_ZONES` key/name (e.g. `'lz_1'`, `'KSC LZ-1'`)."""
    if isinstance(pad, LandingPad):
        return pad
    raw = str(pad).strip().lower()
    norm_key = raw.replace("-", "_").replace(" ", "_")
    if norm_key in KSC_LANDING_ZONES:
        return KSC_LANDING_ZONES[norm_key]
    for key, zone in KSC_LANDING_ZONES.items():
        if raw in zone.name.lower() or norm_key == key or norm_key.endswith(f"_{key}"):
            return zone
    known = ", ".join(sorted(KSC_LANDING_ZONES))
    raise ValueError(f"Unknown landing pad '{pad}'. Known KSC pads: {known}.")


def _choose_symmetric_engine_indices(
    positions_xz: list[tuple[float, float]],
    weights: list[float],
    count: int,
    active_flags: list[bool],
) -> list[int]:
    """Select `count` engine indices minimizing lateral thrust moment around cluster centerline.

    For odd counts (`1, 3, 5, ...`) when a center engine exists, prefers including the center
    engine plus symmetric outer pairs (e.g. `3` on a 7-hex cluster -> center + 2 opposite outer;
    `2` -> 2 opposite outer).
    """
    n = len(positions_xz)
    if n == 0:
        return []
    k = max(1, min(int(count), n))
    if k == n:
        return list(range(n))

    w_sum = sum(max(1.0, w) for w in weights)
    cx = sum(max(1.0, w) * p[0] for p, w in zip(positions_xz, weights)) / w_sum
    cz = sum(max(1.0, w) * p[1] for p, w in zip(positions_xz, weights)) / w_sum

    centered = [(p[0] - cx, p[1] - cz) for p in positions_xz]
    radii = [math.hypot(dx, dz) for dx, dz in centered]
    max_r = max(radii, default=0.0)
    center_tol = max(0.20, 0.20 * max_r)
    is_center = [r <= center_tol for r in radii]
    any_center = any(is_center)

    if k == 1:
        best_idx = min(range(n), key=lambda i: (round(radii[i], 4), 0 if active_flags[i] else 1, i))
        return [best_idx]

    want_center = (k % 2 == 1) and any_center

    if n <= 18:
        best_score: tuple | None = None
        best_comb: tuple[int, ...] = tuple(range(k))
        for comb in itertools.combinations(range(n), k):
            cw = sum(max(1.0, weights[i]) for i in comb)
            mx = sum(max(1.0, weights[i]) * centered[i][0] for i in comb) / cw
            mz = sum(max(1.0, weights[i]) * centered[i][1] for i in comb) / cw
            moment = math.hypot(mx, mz)
            has_ctr = any(is_center[i] for i in comb)
            outer_idxs = [i for i in comb if not is_center[i]]
            if len(outer_idxs) >= 2:
                min_pair = min(
                    math.hypot(
                        centered[a][0] - centered[b][0],
                        centered[a][1] - centered[b][1],
                    )
                    for a, b in itertools.combinations(outer_idxs, 2)
                )
            else:
                min_pair = 0.0
            active_mismatch = sum(0 if active_flags[i] else 1 for i in comb)
            score = (
                round(moment, 4),
                0 if (has_ctr == want_center) else 1,
                -round(min_pair, 4),
                active_mismatch,
                comb,
            )
            if best_score is None or score < best_score:
                best_score = score
                best_comb = comb
        return list(best_comb)

    # Greedy antipodal pairing fallback for unusually large engine clusters (> 18 engines).
    chosen: list[int] = []
    remaining = set(range(n))
    if want_center:
        ctr = min(remaining, key=lambda i: radii[i])
        chosen.append(ctr)
        remaining.remove(ctr)
    while len(chosen) + 2 <= k and len(remaining) >= 2:
        rem_list = sorted(remaining)
        best_pair = min(
            itertools.combinations(rem_list, 2),
            key=lambda ab: math.hypot(
                centered[ab[0]][0] + centered[ab[1]][0],
                centered[ab[0]][1] + centered[ab[1]][1],
            ),
        )
        chosen.extend(best_pair)
        remaining.remove(best_pair[0])
        remaining.remove(best_pair[1])
    while len(chosen) < k and remaining:
        nxt = min(remaining, key=lambda i: radii[i])
        chosen.append(nxt)
        remaining.remove(nxt)
    return sorted(chosen)


def select_landing_engines(
    vessel,
    count: int = 2,
    *,
    part_name: str | None = None,
) -> list:
    """Geometrically select `count` symmetric engines around thrust centerline, shutting down others.

    On a 7-engine hex cluster (`cryoengine-fuji-1` on `oops-alr-500`), `count=2` selects two
    diametrically opposite outer engines and `count=3` selects the center engine plus two opposite
    outer engines, keeping net thrust moment balanced on the centerline.
    """
    engines = list(getattr(getattr(vessel, "parts", None), "engines", ()) or ())
    if part_name is not None:
        engines = [e for e in engines if getattr(getattr(e, "part", None), "name", None) == part_name]
    if not engines:
        return []

    ref = vessel.reference_frame
    positions_xz: list[tuple[float, float]] = []
    weights: list[float] = []
    active_flags: list[bool] = []
    for eng in engines:
        pos = eng.part.position(ref)
        positions_xz.append((float(pos[0]), float(pos[2])))
        w = getattr(eng, "max_vacuum_thrust", None)
        if not isinstance(w, (int, float)) or isinstance(w, bool) or w <= 0.0:
            w = getattr(eng, "max_thrust", 1.0)
        weights.append(max(1.0, float(w or 1.0)))
        active_flags.append(bool(getattr(eng, "active", False)))

    chosen_idxs = set(_choose_symmetric_engine_indices(positions_xz, weights, count, active_flags))
    selected: list = []
    changed = 0
    for idx, eng in enumerate(engines):
        want = idx in chosen_idxs
        if want:
            selected.append(eng)
        if bool(getattr(eng, "active", False)) != want:
            eng.active = want
            changed += 1

    if changed:
        time.sleep(_ENGINE_SETTLE_S)
        log.info("Configured %d/%d symmetric engine(s) active on %s.", len(selected), len(engines), vessel.name)
    else:
        log.debug("Symmetric engine subset already active (%d/%d).", len(selected), len(engines))
    return selected


def _set_aero_surface_deployed(part, want: bool) -> bool:
    """Idempotently deploy or retract one `ModuleAeroSurface` flap part; return True if changed.

    Disables pitch/yaw/roll actuation when stowed (`want=False`) so stowed `ModuleAeroSurface`
    flaps cannot deflect ±42.5 deg during CLIMB/BOOST/BRAKING; re-enables pitch/yaw when deployed.
    """
    cs = getattr(part, "control_surface", None)
    if cs is not None:
        try:
            changed = False
            if getattr(cs, "deflection_override", False):
                cs.deflection_override = False
                changed = True
            for attr, target_val in (
                ("pitch_enabled", want),
                ("yaw_enabled", want),
                ("roll_enabled", False),
            ):
                if hasattr(cs, attr):
                    if bool(getattr(cs, attr)) != target_val:
                        setattr(cs, attr, target_val)
                        changed = True
            if bool(cs.deployed) != want:
                cs.deployed = want
                changed = True
            return changed
        except Exception:
            pass

    for mod in getattr(part, "modules", ()) or ():
        if getattr(mod, "name", None) != "ModuleAeroSurface":
            continue
        changed = False
        deploy_field = None
        deploy_already = None
        ignore_targets = {
            "ignorepitch": not want,
            "ignoreyaw": not want,
            "ignoreroll": True,
        }
        for fld in getattr(mod, "field_list", ()) or ():
            fname = str(getattr(fld, "name", "") or "").lower()
            if fname == "deploy":
                deploy_field = fld
                try:
                    deploy_already = bool(fld.bool_value)
                except Exception:
                    deploy_already = None
            elif fname in ignore_targets:
                want_ign = ignore_targets[fname]
                try:
                    if bool(fld.bool_value) != want_ign:
                        fld.bool_value = want_ign
                        changed = True
                except Exception:
                    pass

        if deploy_already is not None and deploy_already == want:
            return changed

        target_action = "actionextend" if want else "actionretract"
        for act in getattr(mod, "action_list", ()) or ():
            if str(getattr(act, "name", "") or "").lower() == target_action:
                act.activated = True
                return True

        if deploy_field is not None:
            try:
                deploy_field.bool_value = want
                return True
            except Exception:
                pass

        target_verbs = ("extend", "deploy") if want else ("retract",)
        for ev in getattr(mod, "event_list", ()) or ():
            gui = str(getattr(ev, "gui_name", "") or "").lower()
            if getattr(ev, "active", False) and any(v in gui for v in target_verbs):
                ev.trigger()
                return True
        return changed
    return False


@dataclass
class _FlapHandle:
    """Cached aero-flap part, its resolved kRPC `ControlSurface`, and the last commanded deploy state."""

    part: object
    surface: object | None = None
    axis_attrs: tuple[str, ...] = ()
    state: bool | None = None


@dataclass
class BoosterHardware:
    """Booster part/module handles resolved once before flight so in-flight toggles never rescan the vessel."""

    fwd_flaps: list = field(default_factory=list)
    aft_flaps: list = field(default_factory=list)
    leg_modules: list = field(default_factory=list)
    leg_events: list = field(default_factory=list)
    stock_legs: list = field(default_factory=list)
    has_alr: bool = False
    engine_parts: list = field(default_factory=list)
    gimbal_engines: list = field(default_factory=list)
    active_gimbal_engines: list = field(default_factory=list)
    gimbal_limit_dirty: bool = False
    anchor_part: object | None = None
    thermal_parts: list = field(default_factory=list)
    part_count: int = 0
    anchor_to_feet_m: float | None = None
    com_to_feet_ref_m: float = 0.0


def _filter_gimbal_engines(engines) -> list:
    """Return engines supporting writable `Engine.gimbal_limit` with `Engine.gimballed` true (mock-safe)."""
    out = []
    for eng in engines or ():
        if not hasattr(eng, "gimbal_limit"):
            continue
        if hasattr(eng, "gimballed"):
            try:
                if not bool(eng.gimballed):
                    continue
            except Exception:
                continue
        out.append(eng)
    return out


def set_engine_gimbal_limit(engines, limit: float) -> int:
    """Write `Engine.gimbal_limit` on cached gimballed engine handles (1 write RPC per engine)."""
    val = max(0.0, min(1.0, float(limit)))
    changed = 0
    for eng in engines or ():
        try:
            eng.gimbal_limit = val
            changed += 1
        except Exception:
            pass
    return changed


def _restore_gimbal_limits(vessel, hardware: BoosterHardware | None = None) -> int:
    """Restore `Engine.gimbal_limit = 1.0` on all gimballed engines when lowered during descent."""
    if hardware is not None:
        if not hardware.gimbal_limit_dirty:
            return 0
        targets = hardware.gimbal_engines or hardware.active_gimbal_engines
        changed = set_engine_gimbal_limit(targets, _GIMBAL_LIMIT_ASCENT)
        hardware.gimbal_limit_dirty = False
        return changed
    engines = _filter_gimbal_engines(getattr(getattr(vessel, "parts", None), "engines", ()) or ())
    return set_engine_gimbal_limit(engines, _GIMBAL_LIMIT_ASCENT)


def _make_flap_handle(part) -> _FlapHandle:
    """Resolve one flap part's `ControlSurface` and its pitch/yaw enable attributes once."""
    cs = getattr(part, "control_surface", None)
    axes = tuple(a for a in ("pitch_enabled", "yaw_enabled") if cs is not None and hasattr(cs, a))
    return _FlapHandle(part=part, surface=cs, axis_attrs=axes)


def scan_booster_hardware(vessel) -> BoosterHardware:
    """Scan `vessel` once and cache flap, landing-leg, engine, CoM-anchor, and thermal reference handles."""
    hw = BoosterHardware()
    parts_obj = getattr(vessel, "parts", None)
    all_parts = list(getattr(parts_obj, "all", ()) or ())
    clamps = list(getattr(parts_obj, "launch_clamps", ()) or ())
    clamp_parts = [getattr(c, "part", c) for c in clamps]
    hw.part_count = sum(
        1
        for part in all_parts
        if str(getattr(part, "name", "") or "") != "launchClamp1" and not any(part == cp for cp in clamp_parts)
    )
    alr_part = None
    for part in all_parts:
        name = str(getattr(part, "name", "") or "").lower()
        if name.startswith("oops-af-"):
            if "-fwd-" in name:
                hw.fwd_flaps.append(_make_flap_handle(part))
            elif "-aft-" in name:
                hw.aft_flaps.append(_make_flap_handle(part))
        elif name.startswith("oops-alr-"):
            hw.has_alr = True
            if alr_part is None:
                alr_part = part
            for mod in getattr(part, "modules", ()) or ():
                if getattr(mod, "name", None) == "ModuleAnimateGeneric":
                    hw.leg_modules.append(mod)
                    hw.leg_events.append(list(getattr(mod, "event_list", ()) or ()))
    hw.stock_legs = [leg for leg in (getattr(parts_obj, "legs", ()) or ()) if getattr(leg, "deployable", False)]
    all_engines = list(getattr(parts_obj, "engines", ()) or ())
    hw.engine_parts = [getattr(e, "part", e) for e in all_engines]
    hw.gimbal_engines = _filter_gimbal_engines(all_engines)
    hw.active_gimbal_engines = [e for e in hw.gimbal_engines if getattr(e, "active", False)]
    # Rigid structural anchor near the tail: its position in the CoM-origin vessel frame tracks CoM shift.
    hw.anchor_part = hw.engine_parts[0] if hw.engine_parts else alr_part
    candidates = (
        getattr(parts_obj, "root", None),
        hw.fwd_flaps[0].part if hw.fwd_flaps else None,
        hw.aft_flaps[0].part if hw.aft_flaps else None,
        alr_part,
        hw.anchor_part,
    )
    for cand in candidates:
        if cand is not None and not any(cand is seen for seen in hw.thermal_parts):
            hw.thermal_parts.append(cand)
    hw.thermal_parts = hw.thermal_parts[:_MAX_THERMAL_PARTS]
    return hw


def _apply_flap_handle(handle: _FlapHandle, want: bool) -> bool:
    """Drive one cached flap to `want`; write-only (<= 3 RPCs) once its state is known, 0 RPCs if unchanged."""
    if handle.state is not None and handle.state == want:
        return False
    if handle.surface is None or handle.state is None:
        changed = _set_aero_surface_deployed(handle.part, want)
        handle.state = want
        return changed
    try:
        for attr in handle.axis_attrs:
            setattr(handle.surface, attr, want)
        handle.surface.deployed = want
    except Exception:
        handle.state = None
        return _set_aero_surface_deployed(handle.part, want)
    handle.state = want
    return True


def set_flaps(
    vessel,
    *,
    forward: bool = False,
    aft: bool = False,
    hardware: BoosterHardware | None = None,
) -> int:
    """Control `oops-af-*-fwd-*` and `oops-af-*-aft-*` `ModuleAeroSurface` aero flaps independently.

    With cached `hardware` (see `scan_booster_hardware`) no part scan is performed and an unchanged
    request costs zero RPCs; without it the whole vessel is scanned (pad / post-flight use only).
    """
    changed = 0
    if hardware is not None:
        for handle in hardware.fwd_flaps:
            changed += 1 if _apply_flap_handle(handle, bool(forward)) else 0
        for handle in hardware.aft_flaps:
            changed += 1 if _apply_flap_handle(handle, bool(aft)) else 0
    else:
        for part in getattr(getattr(vessel, "parts", None), "all", ()) or ():
            name = str(getattr(part, "name", "") or "").lower()
            if not name.startswith("oops-af-"):
                continue
            if "-fwd-" in name:
                want = bool(forward)
            elif "-aft-" in name:
                want = bool(aft)
            else:
                continue
            if _set_aero_surface_deployed(part, want):
                changed += 1
    if changed:
        log.info("Aero flaps updated (forward=%s, aft=%s, changed=%d).", forward, aft, changed)
    return changed


def _are_legs_deployed(vessel) -> bool:
    """Return True if `oops-alr-*` `ModuleAnimateGeneric` or stock deployable legs are currently deployed."""
    saw_alr = False
    for part in getattr(getattr(vessel, "parts", None), "all", ()) or ():
        name = str(getattr(part, "name", "") or "").lower()
        if not name.startswith("oops-alr-"):
            continue
        for mod in getattr(part, "modules", ()) or ():
            if getattr(mod, "name", None) != "ModuleAnimateGeneric":
                continue
            saw_alr = True
            for ev in getattr(mod, "event_list", ()) or ():
                if not getattr(ev, "active", False):
                    continue
                gui = str(getattr(ev, "gui_name", "") or "").lower()
                if "retract" in gui:
                    return True
                if "deploy" in gui:
                    return False
    if saw_alr:
        return False

    legs = list(getattr(getattr(vessel, "parts", None), "legs", ()) or ())
    deployable = [leg for leg in legs if getattr(leg, "deployable", False)]
    if deployable:
        return any(bool(getattr(leg, "deployed", False)) for leg in deployable)
    return False


def _trigger_leg_event(events, want: bool) -> bool:
    """Trigger the active `ModuleAnimateGeneric` deploy/retract event among `events`; return True if fired."""
    verb = "deploy" if want else "retract"
    for ev in events:
        gui = str(getattr(ev, "gui_name", "") or "").lower()
        if verb in gui and getattr(ev, "active", False):
            ev.trigger()
            return True
    return False


def _trigger_cached_leg_events(hardware: BoosterHardware, want: bool) -> int:
    """Fire cached `oops-alr-*` leg events (~3 RPCs each), re-reading a module's events once if stale."""
    changed = 0
    for idx, mod in enumerate(hardware.leg_modules):
        while len(hardware.leg_events) <= idx:
            hardware.leg_events.append([])
        try:
            fired = _trigger_leg_event(hardware.leg_events[idx], want)
        except Exception:
            fired = False
        if not fired:
            hardware.leg_events[idx] = list(getattr(mod, "event_list", ()) or ())
            fired = _trigger_leg_event(hardware.leg_events[idx], want)
        if fired:
            changed += 1
    return changed


def deploy_landing_legs(vessel, deployed: bool = True, *, hardware: BoosterHardware | None = None) -> int:
    """Deploy or retract landing legs; drives `oops-alr-*` strictly via PAW events without touching Gear.

    With cached `hardware` the call touches only the cached leg modules/events (no vessel part scan).
    """
    want = bool(deployed)
    changed = 0
    use_gear = False

    if hardware is not None:
        if hardware.leg_modules:
            changed += _trigger_cached_leg_events(hardware, want)
        elif not hardware.has_alr:
            use_gear = True
        stock_legs = hardware.stock_legs
    else:
        alr_parts = [
            p
            for p in (getattr(getattr(vessel, "parts", None), "all", ()) or ())
            if str(getattr(p, "name", "") or "").lower().startswith("oops-alr-")
        ]
        if alr_parts:
            # ALR parts bind ToggleAction to Gear while KSP spawns with gear=True; never toggle Gear here.
            for part in alr_parts:
                for mod in getattr(part, "modules", ()) or ():
                    if getattr(mod, "name", None) != "ModuleAnimateGeneric":
                        continue
                    if _trigger_leg_event(getattr(mod, "event_list", ()) or (), want):
                        changed += 1
        else:
            use_gear = True
        stock_legs = getattr(getattr(vessel, "parts", None), "legs", ()) or ()

    if use_gear:
        try:
            cur_gear = bool(vessel.control.gear)
            if cur_gear != want:
                vessel.control.gear = want
                changed += 1
        except Exception:
            pass

    for leg in stock_legs:
        try:
            if getattr(leg, "deployable", False) and bool(leg.deployed) != want:
                leg.deployed = want
                changed += 1
        except Exception:
            pass

    if changed:
        log.info("Landing legs %s (changes=%d).", "DEPLOYED" if want else "RETRACTED", changed)
    return changed


def _extract_bbox_min_y(bbox) -> float | None:
    """Extract the minimum Y coordinate from a kRPC `BoundingBox` struct or `(min, max)` tuple."""
    if bbox is None:
        return None
    min_pt = getattr(bbox, "min", None)
    if min_pt is None and isinstance(bbox, (list, tuple)) and len(bbox) >= 1:
        min_pt = bbox[0]
    if min_pt is None or len(min_pt) < 2:
        return None
    val = float(min_pt[1])
    return val if math.isfinite(val) else None


def _is_engine_or_waterfall_part(part) -> bool:
    """Return True if `part` is an engine or carries `ModuleWaterfallFX` (whose plume corrupts Unity bbox)."""
    if getattr(part, "engine", None) is not None:
        return True
    for mod in getattr(part, "modules", ()) or ():
        mname = str(getattr(mod, "name", "") or "").lower()
        if "waterfall" in mname:
            return True
    return False


def _clamp_angle_to_ref(vec: Vec3, ref: Vec3, max_deg: float) -> Vec3:
    """Clamp unit direction `vec` to within `max_deg` degrees of unit direction `ref`."""
    u_v = unit(vec, fallback=ref)
    u_r = unit(ref)
    max_rad = math.radians(max(0.0, float(max_deg)))
    if max_rad <= 0.0:
        return u_r
    cos_a = max(-1.0, min(1.0, dot(u_v, u_r)))
    if cos_a >= math.cos(max_rad):
        return u_v
    perp = sub(u_v, scale(u_r, cos_a))
    if norm(perp) <= 1e-9:
        return u_r
    return unit(add(scale(u_r, math.cos(max_rad)), scale(unit(perp), math.sin(max_rad))), fallback=u_r)


def can_enter_terminal(
    foot_agl: float,
    v_up: float,
    h_spd: float,
    tilt_deg: float,
    err_deg: float,
    t_go: float,
    dist_aim: float,
    *,
    divert_vertical: bool = False,
    allow_emergency: bool = False,
) -> bool:
    """Return True once the booster reaches the TERMINAL band (`<= 28 m`) slow and upright enough for flare."""
    _ = (t_go, dist_aim, divert_vertical)
    if foot_agl > _TERMINAL_ENTRY_AGL_M or v_up < -12.0:
        return False
    if allow_emergency and foot_agl <= 12.0 and tilt_deg < 35.0:
        return True
    return h_spd <= 4.0 and tilt_deg <= 10.0 and err_deg <= 15.0


def compute_booster_braking_tilt_deg(foot_agl: float) -> float:
    """Return BRAKING/DIVERT max tilt (deg): 25 -> 10 over 180 -> 60 m, 10 -> 3 over 60 -> 28 m."""
    h = float(foot_agl)
    if h >= _BRAKING_TAPER_HIGH_M:
        return _BRAKING_MAX_TILT_DEG
    if h >= _BRAKING_TAPER_MID_M:
        frac = (h - _BRAKING_TAPER_MID_M) / (_BRAKING_TAPER_HIGH_M - _BRAKING_TAPER_MID_M)
        return _BRAKING_MID_TILT_DEG + (_BRAKING_MAX_TILT_DEG - _BRAKING_MID_TILT_DEG) * frac
    if h >= _BRAKING_TAPER_LOW_M:
        frac = (h - _BRAKING_TAPER_LOW_M) / (_BRAKING_TAPER_MID_M - _BRAKING_TAPER_LOW_M)
        return _BRAKING_MIN_TILT_DEG + (_BRAKING_MID_TILT_DEG - _BRAKING_MIN_TILT_DEG) * frac
    return _BRAKING_MIN_TILT_DEG


def compute_booster_aim_alt_m(foot_agl: float) -> float:
    """Return clamped PDG aim height (m) above pad deck so `r_aim_bf` is never above the booster."""
    return min(AIM_ALT_M, max(2.0, 0.6 * max(0.0, float(foot_agl))))


def compute_booster_terminal_tilt_deg(foot_agl: float, h_spd: float = 0.0) -> float:
    """Return TERMINAL max tilt (deg): strict 0 deg <= 20 m or Hspd <= 0.25 m/s; <= 3 deg retro damp 20..28 m."""
    h = float(foot_agl)
    hs = float(h_spd)
    if h <= _TERMINAL_DEAD_VERTICAL_AGL_M or hs <= _TERMINAL_DEAD_VERTICAL_HSPD_MS:
        return 0.0
    alt_frac = min(
        1.0,
        (h - _TERMINAL_DEAD_VERTICAL_AGL_M) / (_TERMINAL_ENTRY_AGL_M - _TERMINAL_DEAD_VERTICAL_AGL_M),
    )
    spd_frac = min(1.0, (hs - _TERMINAL_DEAD_VERTICAL_HSPD_MS) / 0.75)
    return _TERMINAL_MAX_TILT_DEG * alt_frac * spd_frac


def compute_booster_terminal_command(
    foot_agl: float,
    v_up: float,
    v_horiz_vec: Vec3,
    u_up: Vec3,
    g_mag: float,
    max_accel: float,
    touchdown_speed: float,
    *,
    max_tilt_deg: float | None = None,
) -> tuple[Vec3, float]:
    """Compute booster TERMINAL dead-vertical flare command `(thrust_dir, throttle)`.

    Commands monotonic descent `v_up_cmd = -max(touchdown_speed, 0.14 * foot_agl)` with a `>= 0.92 g`
    vertical floor and strict `0.0 deg` vertical lock below 20 m (or whenever `Hspd <= 2.5 m/s`).
    """
    v_up_cmd = -max(float(touchdown_speed), _TERMINAL_DESCENT_GAIN * max(0.0, float(foot_agl)))
    a_up_floor = _TERMINAL_MIN_UP_G_FRAC * g_mag if v_up <= 0.0 else 0.35 * g_mag
    a_up = max(a_up_floor, min(max_accel, g_mag + 1.8 * (v_up_cmd - v_up)))

    h_spd = norm(v_horiz_vec)
    cap_tilt = compute_booster_terminal_tilt_deg(foot_agl, h_spd)
    clamped_tilt = cap_tilt if max_tilt_deg is None else min(cap_tilt, max(0.0, float(max_tilt_deg)))
    if clamped_tilt <= 0.0:
        return (u_up, max(0.0, min(1.0, a_up / max(0.1, max_accel))))

    a_horiz = scale(v_horiz_vec, -_TERMINAL_HORIZ_GAIN)
    a_h_tilt = a_up * math.tan(math.radians(clamped_tilt))
    a_h_thr = math.sqrt(max(0.0, max_accel * max_accel - a_up * a_up))
    a_h_max = min(a_h_tilt, a_h_thr)
    a_h_n = norm(a_horiz)
    if a_h_n > a_h_max and a_h_n > 1e-9:
        a_horiz = scale(a_horiz, a_h_max / a_h_n)

    a_vec = add(scale(u_up, a_up), a_horiz)
    a_mag = norm(a_vec)
    if a_mag <= 1e-6:
        return (u_up, 0.0)
    cmd_dir = scale(a_vec, 1.0 / a_mag)
    throttle = max(0.0, min(1.0, a_mag / max(0.1, max_accel)))
    return (cmd_dir, throttle)


def measure_com_to_feet_m(
    vessel,
    *,
    leg_drop_below_nozzles_m: float = 0.78,
    legs_deployed: bool | None = None,
) -> float:
    """Measure CoM height (m) above the deployed `ALR-50` footpad plane without Waterfall FX bias.

    Excludes `launchClamp1`, engine parts, and any `ModuleWaterfallFX` part from `bounding_box`
    calls (Unity plume meshes extend ~38 m below nozzles at 0% throttle); estimates nozzle floor
    from engine `part.position(ref)[1] - 1.5`, uses non-FX part bboxes (e.g. `oops-alr-500`) for
    deployed legs, and sanity-compares against live `surface_altitude` when `pre_launch`/`landed`.
    Never falls back to raw `vessel.bounding_box(ref)`.
    """
    ref = vessel.reference_frame
    deployed_now = _are_legs_deployed(vessel) if legs_deployed is None else bool(legs_deployed)

    clamps = list(getattr(getattr(vessel, "parts", None), "launch_clamps", ()) or ())
    clamp_parts = [getattr(c, "part", c) for c in clamps]
    engine_parts = [getattr(e, "part", e) for e in (getattr(getattr(vessel, "parts", None), "engines", ()) or ())]

    non_fx_mins: list[float] = []
    engine_nozzle_mins: list[float] = []

    for part in getattr(getattr(vessel, "parts", None), "all", ()) or ():
        if any(part == cp for cp in clamp_parts) or str(getattr(part, "name", "") or "") == "launchClamp1":
            continue
        is_eng = getattr(part, "engine", None) is not None or any(part == ep for ep in engine_parts)
        if is_eng or _is_engine_or_waterfall_part(part):
            if is_eng:
                try:
                    pos = part.position(ref)
                    py = float(pos[1])
                    if math.isfinite(py):
                        engine_nozzle_mins.append(py - _ENGINE_NOZZLE_OFFSET_M)
                except Exception:
                    pass
            continue
        try:
            py = _extract_bbox_min_y(part.bounding_box(ref))
            if py is not None:
                non_fx_mins.append(py)
        except Exception:
            continue

    # Also catch engines exposed only via `vessel.parts.engines` (e.g. partial mocks).
    if not engine_nozzle_mins and engine_parts:
        for ep in engine_parts:
            try:
                pos = ep.position(ref)
                py = float(pos[1])
                if math.isfinite(py):
                    engine_nozzle_mins.append(py - _ENGINE_NOZZLE_OFFSET_M)
            except Exception:
                continue

    non_fx_min_y = min(non_fx_mins) if non_fx_mins else None
    eng_min_y = min(engine_nozzle_mins) if engine_nozzle_mins else None

    est: float | None = None
    if deployed_now:
        candidates: list[float] = []
        if non_fx_min_y is not None:
            candidates.append(max(0.0, -non_fx_min_y))
        if eng_min_y is not None:
            candidates.append(max(0.0, -eng_min_y) + float(leg_drop_below_nozzles_m))
        if candidates:
            est = max(candidates)
    else:
        floors = [y for y in (non_fx_min_y, eng_min_y) if y is not None]
        if floors:
            est = max(0.0, -min(floors)) + float(leg_drop_below_nozzles_m)

    # Sanity-compare against live surface_altitude when resting on pad/surface.
    sit = str(getattr(getattr(vessel, "situation", None), "name", "") or "")
    if sit in ("pre_launch", "landed"):
        srf_alt: float | None = None
        try:
            body_ref = getattr(getattr(getattr(vessel, "orbit", None), "body", None), "reference_frame", None)
            fl = vessel.flight(body_ref) if body_ref is not None else vessel.flight()
            raw_srf = getattr(fl, "surface_altitude", None)
            if isinstance(raw_srf, (int, float)) and not isinstance(raw_srf, bool):
                val = float(raw_srf)
                if math.isfinite(val) and 2.0 <= val <= 45.0:
                    srf_alt = val
        except Exception:
            srf_alt = None
        if srf_alt is not None:
            if est is None:
                est = srf_alt
            elif sit == "landed" and abs(est - srf_alt) > 6.0:
                log.warning(
                    "CoM-to-feet geometry %.1f m disagrees with landed surface_altitude %.1f m — using surface_altitude.",
                    est,
                    srf_alt,
                )
                est = srf_alt
            elif sit == "pre_launch" and est > srf_alt + 8.0:
                log.warning(
                    "CoM-to-feet geometry %.1f m exceeds pre_launch surface_altitude %.1f m — clamping to %.1f m.",
                    est,
                    srf_alt,
                    srf_alt,
                )
                est = srf_alt

    return float(est) if est is not None else 0.0


# ---------------------------------------------------------------------------
# Pure-Python Atmospheric Impact & Booster Guidance Primitives
# ---------------------------------------------------------------------------


def rk4_atmospheric_impact(
    r_bf: Vec3,
    v_bf: Vec3,
    mu: float,
    omega_vec: Vec3,
    target_radius_m: float,
    *,
    drag_k: float = 0.0,
    radius_m: float = 600_000.0,
    scale_height_m: float = _KERBIN_SCALE_HEIGHT_M,
    max_time_s: float = 600.0,
) -> tuple[Vec3, float] | None:
    """Propagate `(r_bf, v_bf)` in the rotating body-fixed frame with quadratic drag to `target_radius_m`."""
    r = r_bf
    v = v_bf
    t = 0.0
    prev_r = r
    prev_t = 0.0
    k_d = max(0.0, float(drag_k))
    h_scale = max(100.0, float(scale_height_m))

    def accel(pos: Vec3, vel: Vec3) -> Vec3:
        a = effective_gravity_bf(pos, vel, mu, omega_vec)
        if k_d > 0.0:
            alt = max(0.0, norm(pos) - radius_m)
            if alt < 12.0 * h_scale:
                spd = norm(vel)
                if spd > 1e-4:
                    rho_rel = math.exp(-alt / h_scale)
                    a = add(a, scale(vel, -k_d * rho_rel * spd))
        return a

    while t < max_time_s:
        rm = norm(r)
        vr = dot(r, v) / max(1.0, rm)
        if rm <= target_radius_m and vr <= 0.0:
            if t <= 0.0:
                return (r, 0.0)
            r0_m = norm(prev_r)
            frac = max(0.0, min(1.0, (r0_m - target_radius_m) / max(1e-6, r0_m - rm)))
            t_imp = prev_t + frac * (t - prev_t)
            r_imp = add(prev_r, scale(sub(r, prev_r), frac))
            return (r_imp, t_imp)

        h_rem = abs(rm - target_radius_m)
        dt = max(0.20, min(2.0, 0.25 * h_rem / max(10.0, norm(v))))
        prev_r = r
        prev_t = t

        k1_r = v
        k1_v = accel(r, v)
        r2 = add(r, scale(k1_r, 0.5 * dt))
        v2 = add(v, scale(k1_v, 0.5 * dt))
        k2_r = v2
        k2_v = accel(r2, v2)
        r3 = add(r, scale(k2_r, 0.5 * dt))
        v3 = add(v, scale(k2_v, 0.5 * dt))
        k3_r = v3
        k3_v = accel(r3, v3)
        r4 = add(r, scale(k3_r, dt))
        v4 = add(v, scale(k3_v, dt))
        k4_r = v4
        k4_v = accel(r4, v4)

        r = add(r, scale(add(add(k1_r, scale(add(k2_r, k3_r), 2.0)), k4_r), dt / 6.0))
        v = add(v, scale(add(add(k1_v, scale(add(k2_v, k3_v), 2.0)), k4_v), dt / 6.0))
        t += dt
    return None


def clamp_tilt_and_rescale_throttle(
    cmd_dir: Vec3,
    raw_thr: float,
    u_local: Vec3,
    max_tilt_deg: float,
) -> tuple[Vec3, float]:
    """Clamp `cmd_dir` tilt to `max_tilt_deg` from `u_local` and rescale `raw_thr` to preserve `a_up`."""
    u_up = unit(u_local)
    u_raw = unit(cmd_dir, fallback=u_up)
    clamped_dir = _clamp_angle_to_ref(u_raw, u_up, max_tilt_deg)
    thr = max(0.0, min(1.0, float(raw_thr)))
    if thr <= 0.0:
        return (clamped_dir, 0.0)
    cos_raw = dot(u_raw, u_up)
    cos_clamped = dot(clamped_dir, u_up)
    if cos_clamped > cos_raw + 1e-9 and cos_clamped > 1e-6:
        thr = max(0.0, min(1.0, thr * (max(0.0, cos_raw) / cos_clamped)))
    return (clamped_dir, thr)


def should_divert_vertical(
    horiz_miss_m: float,
    foot_agl_m: float,
    v_up_ms: float,
    v_horiz_vec: Vec3,
    miss_h_vec: Vec3,
    t_go_s: float,
    *,
    apron_radius_m: float = 36.0,
    max_divert_alt_m: float = _DIVERT_MAX_ALT_M,
) -> bool:
    """Return True when horizontal pad miss exceeds safe divert geometry in BRAKING."""
    if foot_agl_m > max_divert_alt_m:
        return False
    min_miss = max(60.0, float(apron_radius_m) * 1.5)
    if horiz_miss_m <= min_miss:
        return False
    if horiz_miss_m <= 0.5 * max(1.0, float(foot_agl_m)):
        return False
    if v_up_ms > -8.0:
        return True
    t_close = max(1.0, min(float(t_go_s), 30.0))
    closing_miss = norm(sub(miss_h_vec, scale(v_horiz_vec, 0.5 * t_close)))
    return closing_miss > 0.35 * max(1.0, float(foot_agl_m))


def compute_vertical_divert_command(
    foot_agl_m: float,
    v_up_ms: float,
    v_horiz_vec: Vec3,
    u_local: Vec3,
    g_mag: float,
    max_accel: float,
    *,
    drag_up_accel: float = 0.0,
    max_tilt_deg: float = _BRAKING_MAX_TILT_DEG,
    horiz_gain: float = _BRAKING_DAMP_HORIZ_GAIN,
) -> tuple[Vec3, float, float]:
    """Compute monotonic vertical braking + smooth horizontal-velocity damping (zero position chasing).

    Shared by the `60 -> 28 m` BRAKING damping band and high-altitude vertical divert: tracks a
    constant-deceleration vertical curve down to `_TERMINAL_ENTRY_AGL_M` (28 m) at `~3.9 m/s` so
    descent is strictly monotonic with zero low-altitude hovering.
    """
    u_up = unit(u_local)
    v_hand = max(AIM_DESCENT_MS, _TERMINAL_DESCENT_GAIN * _TERMINAL_ENTRY_AGL_M)
    h_rem = max(0.0, float(foot_agl_m) - _TERMINAL_ENTRY_AGL_M)
    g_eff_up = max(0.2 * g_mag, g_mag - max(0.0, float(drag_up_accel)))
    a_net_avail = max(0.5, max_accel - g_eff_up)
    a_brake_nom = 0.65 * a_net_avail
    v_ref_down = math.sqrt(v_hand * v_hand + 2.0 * a_brake_nom * h_rem)
    v_up_cmd = -v_ref_down

    brake_blend = min(1.0, max(0.0, (-v_up_ms - v_hand) / 6.0)) if h_rem > 0.0 else 0.0
    a_fb = g_eff_up + a_brake_nom * brake_blend + 1.2 * (v_up_cmd - v_up_ms)

    # Hard vertical stop floor whenever falling faster than nominal curve or below 28 m.
    a_stop = 0.0
    if v_up_ms < -v_hand and (h_rem <= 0.0 or -v_up_ms >= 0.90 * v_ref_down):
        h_stop = max(3.0, float(foot_agl_m) - 2.0) if h_rem <= 0.0 else max(3.0, h_rem)
        v_end = v_hand if h_rem > 0.0 else AIM_DESCENT_MS
        a_stop = g_eff_up + max(0.0, v_up_ms * v_up_ms - v_end * v_end) / (2.0 * h_stop)

    # Gimbal floor keeps TVC alive without hovering high above ground.
    min_a_up = min(0.55 * g_eff_up, _BRAKING_MIN_GIMBAL_THROTTLE * max_accel)
    a_up = max(min_a_up, min(max_accel, max(a_stop, a_fb)))

    # Smooth damped horizontal-velocity braking strictly inside tilt limit and thrust budget.
    a_horiz = scale(v_horiz_vec, -float(horiz_gain))
    a_h_tilt_cap = a_up * math.tan(math.radians(max(0.0, float(max_tilt_deg))))
    a_h_thr_cap = math.sqrt(max(0.0, max_accel * max_accel - a_up * a_up))
    a_h_cap = min(a_h_tilt_cap, a_h_thr_cap)
    a_h_n = norm(a_horiz)
    if a_h_n > a_h_cap and a_h_n > 1e-6:
        a_horiz = scale(a_horiz, a_h_cap / a_h_n)

    a_vec = add(scale(u_up, a_up), a_horiz)
    a_mag = norm(a_vec)
    t_go = max(0.5, 2.0 * h_rem / max(2.0, abs(min(0.0, v_up_ms)) + v_hand))
    if a_mag <= 1e-4:
        return (u_up, 0.0, t_go)
    cmd_dir = scale(a_vec, 1.0 / a_mag)
    raw_thr = max(0.0, min(1.0, a_mag / max(0.1, max_accel)))
    return (cmd_dir, raw_thr, t_go)


def calibrate_anchor_to_feet(vessel, hardware: BoosterHardware, com_to_feet_m: float) -> float | None:
    """Record the fixed anchor-part -> footpad offset so live CoM-to-feet needs one position read, not a scan."""
    hardware.com_to_feet_ref_m = float(com_to_feet_m)
    hardware.anchor_to_feet_m = None
    anchor = hardware.anchor_part
    if anchor is None:
        return None
    try:
        anchor_y = float(anchor.position(vessel.reference_frame)[1])
    except Exception:
        return None
    if not math.isfinite(anchor_y):
        return None
    hardware.anchor_to_feet_m = float(com_to_feet_m) + anchor_y
    return hardware.anchor_to_feet_m


def track_com_to_feet_m(anchor_pos, anchor_to_feet_m: float | None, ref_com_to_feet_m: float) -> float:
    """Return live CoM height (m) above the footpad plane from one anchor position in `vessel.reference_frame`.

    That frame has its origin at the live CoM with +Y toward the nose, so a rigid part below the CoM
    sits at negative Y and `com_to_feet = -anchor_y + anchor_to_feet_m` follows propellant burn-off
    exactly. The result is clamped to a sane band around the calibration value; missing or non-finite
    data returns `ref_com_to_feet_m`.
    """
    ref = float(ref_com_to_feet_m)
    if anchor_to_feet_m is None or anchor_pos is None:
        return ref
    try:
        anchor_y = float(anchor_pos[1])
    except (TypeError, ValueError, IndexError):
        return ref
    if not math.isfinite(anchor_y):
        return ref
    lo = max(1.0, 0.5 * ref)
    hi = max(lo, 1.75 * ref + 2.0)
    return min(hi, max(lo, -anchor_y + float(anchor_to_feet_m)))


def compute_effective_foot_agl(
    r_bf: Vec3,
    r_pad_deck_bf: Vec3,
    com_to_feet_m: float,
    radar_m: float | None,
    apron_radius_m: float,
) -> float:
    """Return footpad height above ground: pad-deck cross-checked inside apron, live radar outside.

    Between the pad radius and `_PAD_RADAR_BLEND_M` beyond it the two references are blended linearly,
    so crossing the pad edge never steps the guidance height.
    """
    r_pad_mag = norm(r_pad_deck_bf)
    u_pad = unit(r_pad_deck_bf)
    geom_foot_agl = (norm(r_bf) - r_pad_mag) - com_to_feet_m

    if radar_m is not None and math.isfinite(radar_m):
        radar_foot_agl = radar_m - com_to_feet_m
        diff = sub(r_bf, r_pad_deck_bf)
        horiz_dist = norm(sub(diff, scale(u_pad, dot(diff, u_pad))))
        pad_radius = max(_PAD_RADAR_RADIUS_M, float(apron_radius_m) * 1.25)
        pad_foot_agl = geom_foot_agl
        if geom_foot_agl < 120.0:
            if abs(radar_foot_agl - geom_foot_agl) <= 10.0:
                pad_foot_agl = radar_foot_agl
            else:
                pad_foot_agl = min(geom_foot_agl, radar_foot_agl)
        if horiz_dist <= pad_radius:
            return max(0.0, pad_foot_agl)
        blend = min(1.0, (horiz_dist - pad_radius) / _PAD_RADAR_BLEND_M)
        return max(0.0, (1.0 - blend) * pad_foot_agl + blend * radar_foot_agl)
    return max(0.0, geom_foot_agl)


def compute_booster_hop_boost_command(
    r_bf: Vec3,
    v_bf: Vec3,
    r_pad_deck_bf: Vec3,
    mu: float,
    omega_vec: Vec3,
    max_accel: float,
    apex_alt_m: float,
    *,
    drag_accel_bf: Vec3 = (0.0, 0.0, 0.0),
    r_imp_bf: Vec3 | None = None,
    t_imp_s: float | None = None,
    drag_k: float = 0.0,
    radius_m: float = 600_000.0,
    max_tilt_deg: float = _BOOST_MAX_TILT_DEG,
    com_to_feet_m: float = 0.0,
) -> tuple[Vec3, float, float]:
    """Compute Grasshopper boost `(thrust_dir, throttle, dv_rem)` targeting `apex_alt_m` & pad impact.

    `apex_alt_m` is footpad height above the pad deck when `com_to_feet_m` is supplied (CoM height
    for the `0.0` default).
    """
    _ = (drag_accel_bf, r_imp_bf, t_imp_s)
    u_local = unit(r_bf)
    r_pad_mag = norm(r_pad_deck_bf)
    h_above_pad = (norm(r_bf) - r_pad_mag) - max(0.0, float(com_to_feet_m))
    v_up = dot(v_bf, u_local)
    spd = norm(v_bf)
    g_eff = effective_gravity_bf(r_bf, v_bf, mu, omega_vec)
    g_mag = norm(g_eff)

    # Ballistic target plus a bounded analytic coast-drag allowance from the measured drag constant. It
    # depends only on remaining climb height (never on live drag), so MECO cannot stall at high Q.
    dh_rem = max(0.0, float(apex_alt_m) - h_above_pad)
    drag_gain = 1.0
    if drag_k > 0.0 and dh_rem > 0.0:
        alt_mid_m = max(0.0, norm(r_bf) - radius_m + 0.5 * dh_rem)
        x_drag = 2.0 * drag_k * math.exp(-alt_mid_m / _KERBIN_SCALE_HEIGHT_M) * dh_rem
        if x_drag > 1e-9:
            drag_gain = min(_BOOST_COAST_DRAG_CAP, math.expm1(x_drag) / x_drag)
    v_up_req = math.sqrt(2.0 * g_mag * dh_rem * drag_gain)
    dv_up = v_up_req - v_up
    bal_apex_m = h_above_pad + (v_up * v_up) / (2.0 * max(0.1, g_mag) * drag_gain) if v_up > 0.0 else h_above_pad

    meco_dv = _BOOST_MECO_DV_MS
    if h_above_pad >= apex_alt_m or bal_apex_m >= apex_alt_m or dv_up <= meco_dv:
        meco_dir = unit(v_bf, fallback=u_local) if spd > _BOOST_AOA_SPEED_MS else u_local
        return (meco_dir, 0.0, 0.0)

    dv_up_eff = max(0.0, dv_up - meco_dv)

    # Project post-MECO velocity via RK4 so impact prediction matches actual crisp MECO cutoff.
    v_proj = add(v_bf, scale(u_local, dv_up_eff))
    imp = rk4_atmospheric_impact(
        r_bf,
        v_proj,
        mu,
        omega_vec,
        r_pad_mag,
        drag_k=drag_k,
        radius_m=radius_m,
    )
    if imp is not None:
        imp_pos, imp_t = imp
    else:
        t_est = max(8.0, v_up_req / max(1.0, g_mag) + math.sqrt(2.0 * max(100.0, apex_alt_m) / max(1.0, g_mag)))
        imp_pos = add(r_bf, scale(sub(v_bf, scale(u_local, v_up)), t_est))
        imp_t = t_est

    t_burn_est = max(0.0, dv_up_eff / max(1.0, max_accel - g_mag))
    t_horiz = max(4.0, imp_t + 0.5 * t_burn_est)

    miss_vec = sub(r_pad_deck_bf, imp_pos)
    miss_h = sub(miss_vec, scale(u_local, dot(miss_vec, u_local)))
    dv_h = scale(miss_h, 1.0 / max(4.0, t_horiz * 0.90))

    # Zero lateral command in the final 20 m/s before MECO so cutoff hits cleanly at AoA ~ 0 deg.
    in_meco_align = dv_up_eff < _BOOST_ZERO_HORIZ_DV_MS
    if in_meco_align:
        dv_h = (0.0, 0.0, 0.0)

    dv_vec = add(scale(u_local, dv_up_eff), dv_h)
    dv_rem = norm(dv_vec)

    if in_meco_align and spd > _BOOST_AOA_SPEED_MS:
        cmd_dir = unit(v_bf, fallback=u_local)
    else:
        t_b = max(1.2, t_burn_est)
        a_up_cmd = max(0.35 * g_mag, g_mag + dv_up_eff / t_b)
        a_h_cmd = scale(dv_h, 1.0 / t_b)
        a_h_lim = a_up_cmd * math.tan(math.radians(max_tilt_deg))
        a_h_n = norm(a_h_cmd)
        if a_h_n > a_h_lim and a_h_n > 1e-6:
            a_h_cmd = scale(a_h_cmd, a_h_lim / a_h_n)
        cmd_dir = unit(add(scale(u_local, a_up_cmd), a_h_cmd), fallback=u_local)
        if spd > _BOOST_AOA_SPEED_MS:
            cmd_dir = _clamp_angle_to_ref(cmd_dir, unit(v_bf, fallback=u_local), _BOOST_MAX_AOA_DEG)

    # Keep high throttle (>= 75-100%, and always >= 1.25 g net thrust) all the way to crisp MECO.
    min_thr = max(_BOOST_MIN_THROTTLE, min(1.0, 1.25 * g_mag / max(0.1, max_accel)))
    taper_dv = 12.0
    if dv_rem < taper_dv:
        throttle = min(1.0, min_thr + (1.0 - min_thr) * (dv_rem / taper_dv))
    else:
        throttle = 1.0
    return (cmd_dir, throttle, dv_rem)


def compute_tail_first_aero_direction(
    r_bf: Vec3,
    v_bf: Vec3,
    r_pad_deck_bf: Vec3,
    r_imp_bf: Vec3 | None,
    *,
    max_aoa_deg: float = 12.0,
    gain_deg_per_m: float = 0.04,
) -> Vec3:
    """Compute slight-AoA tail-first atmospheric descent attitude steering predicted impact onto pad.

    In tail-first descent, tilting the nose slightly away from the pad error (tail toward error)
    deflects upward airflow away from the pad and creates normal force pushing the booster on-target.
    """
    u_local = unit(r_bf)
    spd = norm(v_bf)
    if spd < 5.0:
        return u_local
    u_retro = scale(v_bf, -1.0 / spd)
    if r_imp_bf is None or spd < 25.0:
        return u_retro

    err_vec = sub(r_pad_deck_bf, r_imp_bf)
    err_perp = sub(err_vec, scale(u_retro, dot(err_vec, u_retro)))
    err_mag = norm(err_perp)
    if err_mag < 2.0:
        return u_retro

    aoa_deg = min(float(max_aoa_deg), float(gain_deg_per_m) * err_mag)
    rad = math.radians(aoa_deg)
    u_tilt = scale(err_perp, -1.0 / err_mag)
    cmd_dir = unit(add(scale(u_retro, math.cos(rad)), scale(u_tilt, math.sin(rad))), fallback=u_retro)

    if dot(cmd_dir, u_local) < 0.35:
        horiz = sub(cmd_dir, scale(u_local, dot(cmd_dir, u_local)))
        cmd_dir = unit(add(scale(unit(horiz), 0.9367), scale(u_local, 0.35)), fallback=u_local)
    return cmd_dir


# ---------------------------------------------------------------------------
# Internal Live Telemetry & Shared Powered-Descent Helpers
# ---------------------------------------------------------------------------


def _read_drag_accel_bf(fl, mass_kg: float) -> Vec3:
    """Read aerodynamic drag acceleration vector (m/s^2) in `body_frame` safely."""
    raw = getattr(fl, "drag_acceleration", None)
    if isinstance(raw, (list, tuple)) and len(raw) == 3:
        vals = tuple(float(x) for x in raw)
        if all(math.isfinite(x) for x in vals):
            return vals  # type: ignore[return-value]
    drag_f = getattr(fl, "drag", None)
    if isinstance(drag_f, (list, tuple)) and len(drag_f) == 3 and mass_kg > 1.0:
        vals = tuple(float(x) / mass_kg for x in drag_f)
        if all(math.isfinite(x) for x in vals):
            return vals  # type: ignore[return-value]
    return (0.0, 0.0, 0.0)


def _update_drag_k(drag_k_ema: float, drag_accel_bf: Vec3, speed_ms: float, alt_m: float) -> float:
    """Update EMA aerodynamic drag constant `drag_k = |a_drag| / (rho_rel * v^2)` from live telemetry."""
    if speed_ms < 25.0:
        return drag_k_ema
    a_d = norm(drag_accel_bf)
    if a_d < 0.05:
        return drag_k_ema
    rho_rel = math.exp(-max(0.0, alt_m) / _KERBIN_SCALE_HEIGHT_M)
    denom = rho_rel * speed_ms * speed_ms
    if denom <= 1e-4:
        return drag_k_ema
    k_inst = max(1e-5, min(2e-2, a_d / denom))
    return 0.25 * k_inst + 0.75 * drag_k_ema


def _peak_skin_temp_k(vessel, parts=None) -> float:
    """Return peak skin temperature (K) across cached thermal reference `parts` (or the whole vessel if None)."""
    scan = parts if parts is not None else (getattr(getattr(vessel, "parts", None), "all", ()) or ())
    peak = 0.0
    for part in scan:
        try:
            val = float(getattr(part, "skin_temperature", 0.0) or 0.0)
        except Exception:
            continue
        if math.isfinite(val) and val > peak:
            peak = val
    return peak


def _has_control_link(vessel) -> bool:
    """Return True if the vessel currently has CommNet link and full control state."""
    try:
        comms = getattr(vessel, "comms", None)
        if comms is not None and not bool(getattr(comms, "can_communicate", True)):
            return False
        ctrl_state = getattr(getattr(vessel, "control", None), "state", None)
        state_name = getattr(ctrl_state, "name", None)
        if isinstance(state_name, str) and state_name != "full":
            return False
    except Exception:
        return True
    return True


def _configure_booster_trajectories(
    ctx: FlightContext,
    body,
    pad: LandingPad,
    r_pad_deck: Vec3,
    body_frame,
    *,
    entry_mode: str = "tail_first",
):
    """Configure `KRPC.Trajectories` for booster descent if installed and available; else return None."""
    tr = getattr(getattr(ctx, "conn", None), "trajectories", None)
    if tr is None or getattr(tr, "available", False) is not True:
        return None
    try:
        dp = tr.descent_profile
        aoa_mode = tr.DescentProfileMode.angle_of_attack
        angles = _BELLY_FLOP_ANGLES if entry_mode == "belly_flop" else _TAIL_FIRST_ANGLES
        for prof_node, ang in zip((dp.entry, dp.high_altitude, dp.low_altitude, dp.final_approach), angles):
            prof_node.mode = aoa_mode
            prof_node.angle = float(ang)
        tr.always_update = True
        tr.set_target(body_frame, r_pad_deck, body)
        return tr
    except Exception as exc:
        log.debug("Trajectories booster configuration skipped: %s", exc)
        return None


def _query_booster_impact(
    tr,
    ctx: FlightContext,
    body_frame,
    r_bf: Vec3,
    v_bf: Vec3,
    mu: float,
    omega_vec: Vec3,
    target_radius_m: float,
    *,
    drag_k: float,
    radius_m: float,
) -> tuple[Vec3, float] | None:
    """Query `KRPC.Trajectories` impact position in `body_frame`, falling back to RK4 drag integration."""
    if tr is not None:
        try:
            pos = tr.impact_position(body_frame)
            if isinstance(pos, (list, tuple)) and len(pos) == 3:
                pos_vec: Vec3 = (float(pos[0]), float(pos[1]), float(pos[2]))
                if all(math.isfinite(x) for x in pos_vec):
                    t_imp = 0.0
                    patch = tr.impact_patch()
                    if patch is not None:
                        end_ut = float(getattr(patch, "end_ut", 0.0) or 0.0)
                        t_imp = max(0.0, end_ut - float(ctx.sc.ut))
                    if t_imp > 0.5:
                        return (pos_vec, t_imp)
        except Exception as exc:
            log.debug("Trajectories impact query fell back to RK4: %s", exc)
    return rk4_atmospheric_impact(
        r_bf,
        v_bf,
        mu,
        omega_vec,
        target_radius_m,
        drag_k=drag_k,
        radius_m=radius_m,
    )


def _landing_available_thrust(vessel, body) -> float:
    """Return conservative sea-level-bounded available thrust (N) for atmospheric suicide-burn timing."""
    cur = float(getattr(vessel, "available_thrust", 0.0) or 0.0)
    if cur <= 0.0 or not getattr(body, "has_atmosphere", False):
        return max(0.0, cur)
    spec = body_spec(str(getattr(body, "name", "") or ""))
    p_atm = spec.thrust_pressure_atm if spec is not None else 1.0
    fn = getattr(vessel, "available_thrust_at", None)
    if callable(fn):
        try:
            sl = float(fn(p_atm))
            if math.isfinite(sl) and sl > 0.0:
                return min(cur, sl)
        except Exception:
            pass
    return cur


def _set_ap_attr(ap, name: str, value) -> bool:
    """Set a verified `SpaceCenter.AutoPilot` property safely across live kRPC and unit-test fakes."""
    ap_dict = getattr(ap, "__dict__", None)
    target = object.__getattribute__(ap, "_target") if isinstance(ap_dict, dict) and "_target" in ap_dict else ap
    tgt_dict = getattr(target, "__dict__", None)
    if not (hasattr(type(target), name) or isinstance(tgt_dict, dict)):
        return False
    try:
        setattr(ap, name, value)
        return True
    except Exception:
        return False


def _configure_booster_autopilot(ap, body_frame, *, target_direction: Vec3 | None = None) -> None:
    """Configure and engage `SpaceCenter.AutoPilot` with lag-tuned gains for 0.50 s Fuji gimbals."""
    ap.reference_frame = body_frame
    ap.target_roll = float("nan")
    if target_direction is not None:
        ap.target_direction = target_direction
    _set_ap_attr(ap, "auto_tune", True)
    _set_ap_attr(ap, "time_to_peak", _AP_TIME_TO_PEAK)
    _set_ap_attr(ap, "overshoot", _AP_OVERSHOOT)
    _set_ap_attr(ap, "max_angular_velocity", _AP_MAX_ANGULAR_VEL_RAD_S)
    _set_ap_attr(ap, "pitch_yaw_attenuation_angle", _AP_PITCH_YAW_ATTENUATION_DEG)
    _set_ap_attr(ap, "target_smoothing_time", _AP_TARGET_SMOOTHING_S)
    ap.engaged = True


def _pad_deck_vector(body, pad: LandingPad, body_frame, radius_m: float) -> Vec3:
    """Return body-fixed vector to `pad` at surveyed concrete `deck_alt_m` (not `surface_height`)."""
    raw = body.surface_position(pad.lat, pad.lon, body_frame)
    u_pad = unit((float(raw[0]), float(raw[1]), float(raw[2])))
    return scale(u_pad, radius_m + float(pad.deck_alt_m))


def _disarm_booster(ctx: FlightContext, tr, body_frame, *, hardware: BoosterHardware | None = None) -> None:
    """Safely cut throttle, restore gimbals, disengage autopilot, stow flaps, and stop warp."""
    if tr is not None:
        try:
            tr.always_update = False
        except Exception:
            pass
    try:
        ctx.vessel.control.throttle = 0.0
    except Exception:
        pass
    try:
        _restore_gimbal_limits(ctx.vessel, hardware)
    except Exception:
        pass
    try:
        ctx.vessel.auto_pilot.engaged = False
    except Exception:
        pass
    try:
        set_flaps(ctx.vessel, forward=False, aft=False, hardware=hardware)
    except Exception:
        pass
    try:
        ctx.vessel.control.sas = True
    except Exception:
        pass
    try:
        if getattr(getattr(ctx.vessel, "situation", None), "name", "") in ("landed", "splashed"):
            ctx.vessel.control.rcs = False
    except Exception:
        pass
    try:
        warp.stop(ctx)
    except Exception:
        pass
    try:
        record_sample(ctx, "surface", force=True, srf_frame=body_frame)
    except Exception:
        pass


@dataclass
class BoosterState:
    """One guidance-tick snapshot of booster state (single stream update when backed by kRPC streams)."""

    ut: float
    sit: str
    r_bf: Vec3
    v_bf: Vec3
    dir_bf: Vec3
    mass: float
    available_thrust: float
    thrust: float
    radar_m: float | None
    drag_accel_bf: Vec3
    g_force: float | None
    q_pa: float | None
    anchor_pos: tuple | None
    skin_k: float


def _finite_or_none(val) -> float | None:
    """Return `val` as a finite float, or None for missing / mock / non-finite values."""
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return None
    out = float(val)
    return out if math.isfinite(out) else None


def _vec3(val) -> Vec3:
    """Coerce a kRPC tuple into a float `Vec3`."""
    return (float(val[0]), float(val[1]), float(val[2]))


def _supports_streams(conn) -> bool:
    """Return True for a live `krpc.Connection` (or a test double flagged `supports_streams = True`)."""
    if conn is None:
        return False
    if getattr(conn, "supports_streams", None) is True:
        return True
    return isinstance(conn, krpc.Connection)


class BoosterTelemetry:
    """High-rate booster telemetry: kRPC streams (0 read RPCs per tick) with a direct-RPC fallback for mocks.

    All streams are refreshed by the same server stream update, so one `snapshot()` reads a single
    physics tick's state except when an update lands mid-read (<= 1 tick of skew). Always call
    `close()` (or use as a context manager) so every stream is removed from the server.
    """

    def __init__(self, ctx, vessel, body_frame, *, anchor_part=None, thermal_parts=(), want_q: bool = False) -> None:
        self._ctx = ctx
        self._vessel = vessel
        self._frame = body_frame
        self._anchor = anchor_part
        self._thermal = list(thermal_parts or ())
        self._want_q = bool(want_q)
        self._streams: list = []
        self._get: dict = {}
        conn = getattr(ctx, "conn", None)
        self._conn = conn if _supports_streams(conn) else None
        if self._conn is not None:
            self._open_streams()

    @property
    def streaming(self) -> bool:
        """True while snapshots are served from kRPC streams."""
        return bool(self._get)

    def _open_streams(self) -> None:
        v = self._vessel
        frame = self._frame
        try:
            fl = v.flight(frame)
            calls: dict = {
                "ut": (getattr, self._ctx.sc, "ut"),
                "situation": (getattr, v, "situation"),
                "position": (v.position, frame),
                "velocity": (v.velocity, frame),
                "direction": (v.direction, frame),
                "mass": (getattr, v, "mass"),
                "available_thrust": (getattr, v, "available_thrust"),
                "thrust": (getattr, v, "thrust"),
                "surface_altitude": (getattr, fl, "surface_altitude"),
                "drag_acceleration": (getattr, fl, "drag_acceleration"),
                "g_force": (getattr, fl, "g_force"),
            }
            if self._want_q:
                calls["dynamic_pressure"] = (getattr, fl, "dynamic_pressure")
            if self._anchor is not None:
                calls["anchor"] = (self._anchor.position, v.reference_frame)
            for idx, part in enumerate(self._thermal):
                calls[f"skin{idx}"] = (getattr, part, "skin_temperature")
            for key, call in calls.items():
                stream = self._conn.add_stream(*call)
                self._streams.append(stream)
                self._get[key] = stream
            for stream in self._streams:
                stream()  # block for each first value now, never inside the guidance loop
        except Exception as exc:
            log.warning("kRPC telemetry streams unavailable (%s) — using direct RPC reads.", exc)
            self.close()

    def close(self) -> None:
        """Remove every stream from the server (idempotent; never raises)."""
        streams, self._streams = self._streams, []
        self._get = {}
        for stream in streams:
            try:
                stream.remove()
            except Exception:
                pass

    def __enter__(self) -> "BoosterTelemetry":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    def snapshot(self) -> BoosterState:
        """Return the current booster state from streams, or via direct RPC reads when unavailable."""
        if self._get:
            try:
                return self._snapshot_streams()
            except Exception as exc:
                log.warning("kRPC telemetry stream read failed (%s) — reverting to direct RPC reads.", exc)
                self.close()
        return self._snapshot_direct()

    def _snapshot_streams(self) -> BoosterState:
        raw = {key: stream() for key, stream in self._get.items()}
        mass = float(raw["mass"])
        skins = [_finite_or_none(raw[k]) for k in raw if k.startswith("skin")]
        anchor = raw.get("anchor")
        return BoosterState(
            ut=float(raw["ut"]),
            sit=str(getattr(raw["situation"], "name", raw["situation"])),
            r_bf=_vec3(raw["position"]),
            v_bf=_vec3(raw["velocity"]),
            dir_bf=_vec3(raw["direction"]),
            mass=mass,
            available_thrust=float(raw["available_thrust"]),
            thrust=float(raw["thrust"]),
            radar_m=_finite_or_none(raw["surface_altitude"]),
            drag_accel_bf=_read_drag_accel_bf(SimpleNamespace(drag_acceleration=raw["drag_acceleration"]), mass),
            g_force=_finite_or_none(raw["g_force"]),
            q_pa=_finite_or_none(raw.get("dynamic_pressure")),
            anchor_pos=tuple(anchor) if anchor is not None else None,
            skin_k=max((x for x in skins if x is not None), default=0.0),
        )

    def _snapshot_direct(self) -> BoosterState:
        v = self._vessel
        frame = self._frame
        ut = _finite_or_none(getattr(getattr(self._ctx, "sc", None), "ut", None))
        sit = v.situation
        r_bf = _vec3(v.position(frame))
        v_bf = _vec3(v.velocity(frame))
        dir_bf = _vec3(v.direction(frame))
        mass = float(v.mass)
        avail = float(v.available_thrust)
        thrust = float(v.thrust)
        fl = v.flight(frame)
        anchor_pos = None
        if self._anchor is not None:
            try:
                anchor_pos = tuple(self._anchor.position(v.reference_frame))
            except Exception:
                anchor_pos = None
        return BoosterState(
            ut=ut if ut is not None else math.nan,
            sit=str(getattr(sit, "name", sit)),
            r_bf=r_bf,
            v_bf=v_bf,
            dir_bf=dir_bf,
            mass=mass,
            available_thrust=avail,
            thrust=thrust,
            radar_m=_finite_or_none(getattr(fl, "surface_altitude", None)),
            drag_accel_bf=_read_drag_accel_bf(fl, mass),
            g_force=None,
            q_pa=_finite_or_none(getattr(fl, "dynamic_pressure", None)) if self._want_q else None,
            anchor_pos=anchor_pos,
            skin_k=_peak_skin_temp_k(None, parts=self._thermal) if self._thermal else 0.0,
        )


class _LoopClock:
    """Track the guidance-loop period (game UT preferred, wall clock fallback) for trigger lead and stall watchdog."""

    def __init__(self) -> None:
        self.dt_ema = _LOOP_DT_S
        self.max_dt = 0.0
        self.slow_ticks = 0
        self._prev_ut: float | None = None
        self._prev_wall: float | None = None
        self._last_warn = -1e9

    def reset(self) -> None:
        """Forget the previous tick (call after deliberate housekeeping such as MECO engine reconfiguration)."""
        self._prev_ut = None
        self._prev_wall = None

    def tick(self, ut: float, wall: float, phase: str) -> float | None:
        """Record one loop tick; warn (rate-limited) whenever its period exceeds `_LOOP_WATCHDOG_S`."""
        dt: float | None = None
        ut_ok = isinstance(ut, float) and math.isfinite(ut)
        if ut_ok and self._prev_ut is not None and 0.0 < (ut - self._prev_ut) < 30.0:
            dt = ut - self._prev_ut
        elif self._prev_wall is not None and (not ut_ok or self._prev_ut is None):
            dt = max(0.0, wall - self._prev_wall)
        self._prev_ut = ut if ut_ok else None
        self._prev_wall = wall
        if dt is None:
            return None
        self.dt_ema = 0.8 * self.dt_ema + 0.2 * min(dt, 2.0)
        self.max_dt = max(self.max_dt, dt)
        if dt > _LOOP_WATCHDOG_S:
            self.slow_ticks += 1
            if (wall - self._last_warn) >= 2.0:
                log.warning(
                    "Booster [%s] guidance tick %.0f ms exceeds %.0f ms watchdog (EMA %.0f ms, %d slow tick(s)).",
                    phase,
                    dt * 1000.0,
                    _LOOP_WATCHDOG_S * 1000.0,
                    self.dt_ema * 1000.0,
                    self.slow_ticks,
                )
                self._last_warn = wall
        return dt

    def lead_time_s(self) -> float:
        """Return the ignition-trigger lead time `clamp(0.45 + 2 * dt_loop, 0.75, 1.50)` seconds."""
        return min(_LEAD_TIME_MAX_S, max(_LEAD_TIME_MIN_S, _LEAD_TIME_BASE_S + 2.0 * self.dt_ema))


def _log_krpc_server_status(ctx) -> None:
    """Log the kRPC server rate-control settings and live frame/RPC statistics once (silent for mocks)."""
    try:
        status = ctx.conn.krpc.get_status()
        settings = status.settings
        stats = status.statistics
        adaptive = settings.adaptive_rate_control
        if not isinstance(adaptive, bool):
            return
        log.info(
            "kRPC server: adaptive_rate_control=%s target_frame_rate=%s max_time_per_frame=%s us | "
            "frame_rate=%.0f fps budget_per_frame=%.2f ms rpc_rate=%.0f/s",
            adaptive,
            settings.target_frame_rate,
            settings.max_time_per_frame,
            float(getattr(stats, "frame_rate", math.nan)),
            float(getattr(stats, "budget_per_frame", math.nan)) * 1000.0,
            float(getattr(stats, "rpc_rate", math.nan)),
        )
    except Exception:
        pass


def _blend_braking_thrust(cur_thrust_n: float, sl_thrust_n: float, has_atmosphere: bool) -> float:
    """Return descent-mean braking thrust (N) from live thrust and cached sea-level thrust (0 RPCs)."""
    cur = max(0.0, float(cur_thrust_n))
    if cur <= 0.0 or not has_atmosphere or sl_thrust_n <= 0.0:
        return cur
    return min(cur, 0.5 * (cur + min(cur, float(sl_thrust_n))))


def _select_landing_engines_for_twr(
    vessel,
    body,
    count: int,
    weight_n: float,
    *,
    label: str,
    min_twr: float = _MIN_LANDING_SL_TWR,
) -> tuple[list, float]:
    """Select `count` symmetric landing engines, stepping up until sea-level TWR >= `min_twr` if possible."""
    active = select_landing_engines(vessel, count=count)
    total = len(list(getattr(getattr(vessel, "parts", None), "engines", ()) or ()))
    sl_twr = _landing_available_thrust(vessel, body) / max(1.0, weight_n)
    while active and sl_twr < min_twr and len(active) < total:
        bumped = min(total, len(active) + 1)
        log.warning(
            "%s landing SL TWR %.2f with %d engine(s) < %.2f — stepping up to %d engine(s).",
            label,
            sl_twr,
            len(active),
            min_twr,
            bumped,
        )
        stepped = select_landing_engines(vessel, count=bumped)
        if len(stepped) <= len(active):
            break
        active = stepped
        sl_twr = _landing_available_thrust(vessel, body) / max(1.0, weight_n)
    if active and sl_twr < min_twr:
        log.warning(
            "%s landing SL TWR %.2f stays below %.2f with %d/%d engine(s) — thin braking margin.",
            label,
            sl_twr,
            min_twr,
            len(active),
            total,
        )
    return active, sl_twr


def _pnr_prealign_due(
    foot_agl: float,
    v_up: float,
    g_mag: float,
    drag_eff_bf: Vec3,
    u_local: Vec3,
    max_accel_brake: float,
    lead_s: float,
) -> bool:
    """Return True once the point-of-no-return ignition guard is within `_PNR_PREALIGN_LEAD_S` of firing."""
    if v_up >= -1.0:
        return False
    g_stop = max(0.0, g_mag - dot(drag_eff_bf, u_local))
    t_pnr = vertical_pnr_time_s(foot_agl - 3.0, -v_up, g_stop, max(0.3, max_accel_brake - g_stop))
    return t_pnr <= lead_s + _PNR_GUARD_EXTRA_S + _PNR_PREALIGN_LEAD_S


def _command_ignition(ap, control, cur_dir: Vec3, cmd_dir: Vec3, throttle: float, u_local: Vec3) -> float:
    """Write braking attitude + alignment-gated throttle immediately (2 RPCs); return the commanded throttle."""
    thr, _ = alignment_gate(
        cur_dir,
        cmd_dir,
        throttle,
        max_err_deg=35.0,
        min_gimbal_throttle=_BRAKING_MIN_GIMBAL_THROTTLE,
        u_up=u_local,
    )
    ap.target_direction = cmd_dir
    control.throttle = thr
    return thr


def is_hard_impact(impact_speed_ms: float, touchdown_speed: float, parts_now: int = 0, parts_initial: int = 0) -> bool:
    """Return True when the pre-contact closing speed or lost parts mark a crash rather than a landing."""
    if impact_speed_ms > max(_HARD_IMPACT_MIN_MS, _HARD_IMPACT_TD_FACTOR * float(touchdown_speed)):
        return True
    return 0 < parts_now < parts_initial


def _count_parts(vessel) -> int:
    """Return the vessel's current part count (0 if unreadable)."""
    try:
        return len(list(getattr(getattr(vessel, "parts", None), "all", ()) or ()))
    except Exception:
        return 0


def entry_rcs_wanted(q_pa: float, err_deg: float, currently_on: bool) -> bool:
    """Return whether RCS should assist during unpowered ENTRY: low dynamic pressure or large attitude error."""
    if q_pa < _ENTRY_RCS_Q_ON_PA or err_deg > _ENTRY_RCS_ERR_ON_DEG:
        return True
    return bool(currently_on) and (q_pa < _ENTRY_RCS_Q_OFF_PA or err_deg > _ENTRY_RCS_ERR_OFF_DEG)


def _read_signal_strength(vessel) -> float | None:
    """Return CommNet signal strength in `[0, 1]`, or None when unavailable."""
    return _finite_or_none(getattr(getattr(vessel, "comms", None), "signal_strength", None))


def should_prearm_blackout_sas(
    *,
    crew_count: int,
    alt_km: float,
    speed_ms: float,
    has_link: bool,
    signal_strength: float | None = None,
    signal_ref: float = 0.0,
    skin_k: float = 0.0,
) -> bool:
    """Return True when an uncrewed booster should hand attitude to stock SAS retrograde for plasma blackout.

    Pre-arms while the link is still alive once signal strength has decayed below half its pre-entry
    reference (or skin heating marks plasma onset) inside the hypersonic band; still engages after an
    abrupt link loss as a last resort.
    """
    if crew_count > 0 or speed_ms <= _BLACKOUT_MIN_SPEED_MS or alt_km < _BLACKOUT_MIN_ALT_KM:
        return False
    if not has_link:
        return alt_km <= _BLACKOUT_LOST_LINK_MAX_ALT_KM
    if alt_km > _BLACKOUT_MAX_ALT_KM:
        return False
    if signal_strength is not None and signal_strength < max(0.25, 0.5 * signal_ref):
        return True
    return alt_km <= _BLACKOUT_THERMAL_MAX_ALT_KM and skin_k >= _BLACKOUT_PREARM_SKIN_K


def blackout_sas_cleared(
    *,
    alt_km: float,
    speed_ms: float,
    has_link: bool,
    signal_strength: float | None = None,
    signal_ref: float = 0.0,
    skin_k: float = 0.0,
) -> bool:
    """Return True when blackout SAS hold can hand attitude back to the kRPC autopilot."""
    if alt_km < _BLACKOUT_MIN_ALT_KM or speed_ms < _BLACKOUT_CLEAR_SPEED_MS:
        return True
    if not has_link:
        return False
    if signal_strength is None:
        return True
    return signal_strength >= max(0.5, 0.8 * signal_ref) and skin_k < 0.9 * _BLACKOUT_PREARM_SKIN_K


def _run_powered_descent(
    ctx: FlightContext,
    pad: LandingPad,
    *,
    r_pad_deck: Vec3,
    mu: float,
    omega_vec: Vec3,
    body_frame,
    touchdown_speed: float,
    leg_deploy_alt_m: float,
    initial_t_go: float | None = None,
    legs_deployed: bool = False,
    flaps_stowed: bool = False,
    hardware: BoosterHardware | None = None,
    telem: BoosterTelemetry | None = None,
    ignition_throttle: float = 0.0,
) -> Outcome:
    """Execute shared BRAKING (ZEM/ZEV PDG) -> TERMINAL flare -> touchdown & settle on `pad`.

    Callers that already commanded ignition pass their cached `hardware`, `telem`, and
    `ignition_throttle`; nothing here scans parts or blocks on the recorder before the first
    braking throttle command. Each tick reads one telemetry snapshot, writes attitude + throttle,
    and only then performs housekeeping (flap stow, leg deploy, recorder).
    """
    v = ctx.vessel
    ap = v.auto_pilot
    control = v.control
    u_pad = unit(r_pad_deck)
    r_pad_mag = norm(r_pad_deck)
    v_aim_bf = scale(u_pad, -AIM_DESCENT_MS)

    # Standalone entry without a caller cache: one hardware scan + CoM calibration before the loop.
    if hardware is None:
        hardware = scan_booster_hardware(v)
        calibrate_anchor_to_feet(v, hardware, measure_com_to_feet_m(v, legs_deployed=legs_deployed))
    com_ref_m = hardware.com_to_feet_ref_m
    com_to_feet_m = com_ref_m
    own_telem = telem is None
    if telem is None:
        telem = BoosterTelemetry(ctx, v, body_frame, anchor_part=hardware.anchor_part)

    # Re-engaging an engaged kRPC autopilot restarts its 0.5 s soft start, so only engage when needed.
    try:
        if not bool(getattr(ap, "engaged", False)):
            control.sas = False
            _configure_booster_autopilot(ap, body_frame)
    except Exception:
        pass

    phase = "BRAKING"
    divert_vertical = False
    rcs_assist = bool(getattr(control, "rcs", False))
    if rcs_assist and ignition_throttle > 0.0:
        # Engines are already lit by the caller: gimbals fly BRAKING, RCS only re-assists on large attitude error.
        try:
            control.rcs = False
        except Exception:
            pass
        rcs_assist = False
    braking_gimbal_engines = hardware.active_gimbal_engines or hardware.gimbal_engines
    if braking_gimbal_engines:
        set_engine_gimbal_limit(braking_gimbal_engines, _GIMBAL_LIMIT_BRAKING)
        hardware.gimbal_limit_dirty = True
    t_go_prev = initial_t_go
    t_go = float(initial_t_go) if initial_t_go is not None else 0.0
    dry_since: float | None = None
    last_info = 0.0
    last_debug = 0.0
    cmd_thr = max(0.0, float(ignition_throttle))
    flaps_open_at_ignition = not flaps_stowed
    flap_stow_start: float | None = None
    post_ignition_done = False
    initial_parts = hardware.part_count
    last_air_v_up: float | None = None
    last_air_spd: float | None = None
    peak_g = 0.0
    clock = _LoopClock()

    try:
        while True:
            st = telem.snapshot()
            sit = st.sit
            r_bf = st.r_bf
            v_bf = st.v_bf
            cur_dir = st.dir_bf
            now = time.monotonic()
            clock.tick(st.ut, now, phase)

            com_to_feet_m = track_com_to_feet_m(st.anchor_pos, hardware.anchor_to_feet_m, com_ref_m)
            foot_agl = compute_effective_foot_agl(r_bf, r_pad_deck, com_to_feet_m, st.radar_m, pad.apron_radius_m)
            aim_alt = compute_booster_aim_alt_m(foot_agl)
            r_aim_bf = scale(u_pad, r_pad_mag + com_to_feet_m + aim_alt)

            u_local = unit(r_bf)
            v_up = dot(v_bf, u_local)
            v_horiz_vec = sub(v_bf, scale(u_local, v_up))
            h_spd = norm(v_horiz_vec)
            spd = norm(v_bf)

            mass_now = max(1.0, st.mass)
            max_accel = st.available_thrust / mass_now
            r_now_mag = norm(r_bf)
            g_mag = mu / max(1.0, r_now_mag * r_now_mag)
            drag_accel_bf = st.drag_accel_bf
            if flaps_open_at_ignition and (flap_stow_start is None or (now - flap_stow_start) < _FLAP_STOW_RAMP_S):
                stow_frac = 0.0 if flap_stow_start is None else max(0.0, min(1.0, (now - flap_stow_start) / _FLAP_STOW_RAMP_S))
                drag_frac = _DRAG_CREDIT_OPEN_FLAPS_FRAC + (_DRAG_CREDIT_FRAC - _DRAG_CREDIT_OPEN_FLAPS_FRAC) * stow_frac
            else:
                drag_frac = _DRAG_CREDIT_FRAC
            drag_eff_bf = scale(drag_accel_bf, drag_frac)
            if st.g_force is not None:
                peak_g = max(peak_g, st.g_force)

            if sit in ("landed", "splashed"):
                control.throttle = 0.0
                ap.engaged = False
                control.sas = True
                set_flaps(v, forward=False, aft=False, hardware=hardware)
                fl = v.flight(body_frame)
                diff = sub(r_bf, r_pad_deck)
                miss_m = norm(sub(diff, scale(u_pad, dot(diff, u_pad))))
                post_spd = float(getattr(fl, "speed", spd))
                contact_g = _finite_or_none(getattr(fl, "g_force", None))
                if contact_g is not None:
                    peak_g = max(peak_g, contact_g)
                # Honest impact speed: last airborne (pre-contact) closing speed, never the post-rebound reading.
                if last_air_spd is not None and last_air_v_up is not None:
                    impact_spd = max(last_air_spd, abs(last_air_v_up))
                    impact_v_up = last_air_v_up
                else:
                    impact_spd = post_spd
                    impact_v_up = v_up
                parts_now = _count_parts(v) if initial_parts > 0 else 0
                hard = is_hard_impact(impact_spd, touchdown_speed, parts_now, initial_parts)
                play_jingle("abort_warn" if hard else "touchdown")
                log.info(
                    "Booster touchdown at %s (miss %.1f m, impact %.2f m/s [Vspd %+.2f], post-contact %.2f m/s, "
                    "peak %.1f g, parts %d/%d, lat=%+.5f, lon=%+.5f).",
                    pad.name,
                    miss_m,
                    impact_spd,
                    impact_v_up,
                    post_spd,
                    peak_g,
                    parts_now,
                    initial_parts,
                    float(getattr(fl, "latitude", pad.lat)),
                    float(getattr(fl, "longitude", pad.lon)),
                )
                record_sample(ctx, "surface", force=True, srf_frame=body_frame)
                if hard:
                    record_event(ctx, "surface", f"Booster Hard Impact ({impact_spd:.1f} m/s)", srf_frame=body_frame)
                    try:
                        control.rcs = False
                    except Exception:
                        pass
                    return Failed(
                        reason=(
                            f"Hard impact at {pad.name} ({impact_spd:.1f} m/s closing, peak {peak_g:.1f} g, "
                            f"parts {parts_now}/{initial_parts}, miss {miss_m:.1f} m)."
                        )
                    )
                record_event(ctx, "surface", f"Booster Touchdown ({miss_m:.1f} m)", srf_frame=body_frame)
                res = wait_until_settled(ctx, hold_sec=4.0)
                try:
                    ctx.vessel.control.rcs = False
                except Exception:
                    pass
                if isinstance(res, Ok):
                    return Ok(detail=f"Landed {miss_m:.1f} m from {pad.name} ({impact_spd:.2f} m/s)")
                return res

            last_air_v_up = v_up
            last_air_spd = spd
            last_cmd_thr = cmd_thr
            err_deg = 0.0
            diag_extra = ""
            pad_delta = sub(r_pad_deck, r_bf)
            miss_h_vec = sub(pad_delta, scale(u_local, dot(pad_delta, u_local)))
            horiz_miss = norm(miss_h_vec)

            if phase == "BRAKING":
                braking_tilt_deg = compute_booster_braking_tilt_deg(foot_agl)
                in_damping_band = foot_agl <= _BRAKING_PDG_MIN_AGL_M

                if not divert_vertical and not in_damping_band:
                    g_eff = effective_gravity_bf(r_bf, v_bf, mu, omega_vec)
                    cmd_dir, raw_thr, t_go = compute_pdg_command(
                        r_bf,
                        v_bf,
                        r_aim_bf,
                        v_aim_bf,
                        g_eff,
                        max_accel,
                        t_go_prev=t_go_prev,
                        drag_accel_bf=drag_eff_bf,
                        max_tilt_deg=braking_tilt_deg,
                        aim_alt_m=aim_alt,
                        horiz_lead_s=2.5,
                    )
                    cmd_dir, raw_thr = clamp_tilt_and_rescale_throttle(
                        cmd_dir, raw_thr, u_local, braking_tilt_deg
                    )
                    if should_divert_vertical(
                        horiz_miss,
                        foot_agl,
                        v_up,
                        v_horiz_vec,
                        miss_h_vec,
                        t_go,
                        apron_radius_m=pad.apron_radius_m,
                    ):
                        divert_vertical = True
                        log.warning(
                            "Booster pad unreachable (horiz_miss %.0f m > 0.5 * %.0f m AGL) — "
                            "switching to safe vertical touchdown.",
                            horiz_miss,
                            foot_agl,
                        )
                        record_event(ctx, "landing", "Booster Vertical Divert", srf_frame=body_frame)

                if divert_vertical or in_damping_band:
                    cmd_dir, raw_thr, t_go = compute_vertical_divert_command(
                        foot_agl,
                        v_up,
                        v_horiz_vec,
                        u_local,
                        g_mag,
                        max_accel,
                        drag_up_accel=dot(drag_eff_bf, u_local),
                        max_tilt_deg=braking_tilt_deg,
                        horiz_gain=0.50 if divert_vertical else _BRAKING_DAMP_HORIZ_GAIN,
                    )

                t_go_prev = t_go
                gated_thr, err_deg = alignment_gate(
                    cur_dir,
                    cmd_dir,
                    raw_thr,
                    max_err_deg=35.0,
                    min_gimbal_throttle=_BRAKING_MIN_GIMBAL_THROTTLE,
                    u_up=u_local,
                )
                # Flight-critical writes first: attitude + throttle, then RCS assist and housekeeping.
                ap.target_direction = cmd_dir
                control.throttle = gated_thr
                cmd_thr = gated_thr
                if err_deg > _BRAKING_RCS_ON_ERR_DEG and not rcs_assist:
                    try:
                        control.rcs = True
                    except Exception:
                        pass
                    rcs_assist = True
                elif err_deg < _BRAKING_RCS_OFF_ERR_DEG and rcs_assist:
                    try:
                        control.rcs = False
                    except Exception:
                        pass
                    rcs_assist = False

                if not legs_deployed and (foot_agl <= leg_deploy_alt_m or t_go <= _LEG_DEPLOY_T_GO_S):
                    deploy_landing_legs(v, deployed=True, hardware=hardware)
                    legs_deployed = True
                    log.info(
                        "Deployed landing legs at %.0f m foot AGL (t_go %.1f s, CoM-feet %.1f m).",
                        foot_agl,
                        t_go,
                        com_to_feet_m,
                    )

                dist_aim = norm(sub(r_bf, r_aim_bf))
                tilt_deg = math.degrees(math.acos(max(-1.0, min(1.0, dot(unit(cur_dir), u_local)))))
                mode_tag = "DIVERT" if divert_vertical else ("DAMP" if in_damping_band else f"dist={dist_aim:.0f}m")
                diag_extra = f"t_go={t_go:.1f}s {mode_tag}"
                if can_enter_terminal(
                    foot_agl,
                    v_up,
                    h_spd,
                    tilt_deg,
                    err_deg,
                    t_go,
                    dist_aim,
                    divert_vertical=divert_vertical,
                    allow_emergency=True,
                ):
                    phase = "TERMINAL"
                    if braking_gimbal_engines:
                        set_engine_gimbal_limit(braking_gimbal_engines, _GIMBAL_LIMIT_TERMINAL)
                        hardware.gimbal_limit_dirty = True
                    if not legs_deployed:
                        deploy_landing_legs(v, deployed=True, hardware=hardware)
                        legs_deployed = True
                    if not rcs_assist:
                        try:
                            control.rcs = True
                        except Exception:
                            pass
                        rcs_assist = True
                    log.info(
                        "Booster BRAKING -> TERMINAL (foot AGL %.1f m, Vspd %+.1f m/s, Hspd %.2f m/s).",
                        foot_agl,
                        v_up,
                        h_spd,
                    )
                    record_event(ctx, "landing", "Booster Terminal Flare", srf_frame=body_frame)

            # TERMINAL flies on the same tick it is entered (no skipped guidance cycle).
            if phase == "TERMINAL":
                term_tilt_deg = compute_booster_terminal_tilt_deg(foot_agl, h_spd)
                cmd_dir, raw_thr = compute_booster_terminal_command(
                    foot_agl,
                    v_up,
                    v_horiz_vec,
                    u_local,
                    g_mag,
                    max_accel,
                    touchdown_speed,
                    max_tilt_deg=term_tilt_deg,
                )
                gated_thr, err_deg = alignment_gate(
                    cur_dir,
                    cmd_dir,
                    raw_thr,
                    max_err_deg=45.0,
                    min_gimbal_throttle=_BRAKING_MIN_GIMBAL_THROTTLE,
                    u_up=u_local,
                )
                cos_tilt = dot(unit(cur_dir), u_local)
                tilt_now_deg = math.degrees(math.acos(max(-1.0, min(1.0, cos_tilt))))
                if tilt_now_deg < _TERMINAL_G_FLOOR_MAX_TILT_DEG and max_accel > 0.1 and cos_tilt > 0.5:
                    target_up_a = (
                        _TERMINAL_MIN_UP_G_FRAC * g_mag
                        if v_up <= 0.0
                        else min(raw_thr * max_accel, _TERMINAL_MIN_UP_G_FRAC * g_mag)
                    )
                    gated_thr = max(gated_thr, min(1.0, target_up_a / (max_accel * cos_tilt)))
                ap.target_direction = cmd_dir
                control.throttle = gated_thr
                cmd_thr = gated_thr
                if not rcs_assist:
                    try:
                        control.rcs = True
                    except Exception:
                        pass
                    rcs_assist = True
                diag_extra = f"foot_agl={foot_agl:.1f}m tilt_cap={term_tilt_deg:.1f}deg"

            # Post-ignition housekeeping strictly after the first braking command; never call record_sample in BRAKING/TERMINAL.
            if not post_ignition_done:
                post_ignition_done = True
                set_flaps(v, forward=False, aft=False, hardware=hardware)
                flap_stow_start = time.monotonic()
                parts_entry = _count_parts(v)
                if parts_entry > 0:
                    initial_parts = parts_entry
                record_event(ctx, "landing", f"Booster Suicide Burn ({pad.name})", srf_frame=body_frame)

            if last_cmd_thr > 0.05 and st.thrust < 0.1:
                if dry_since is None:
                    dry_since = now
                elif (now - dry_since) >= 1.5:
                    return BurnedOut(detail=f"Booster engine burnout during {phase} at {foot_agl:.0f} m AGL.")
            else:
                dry_since = None

            if (now - last_info) >= 10.0:
                log.info(
                    "Booster [%s]: FootAGL %.0f m | Vspd %+.1f m/s | Hspd %.1f m/s | Err %.1f deg | %s",
                    phase,
                    foot_agl,
                    v_up,
                    h_spd,
                    err_deg,
                    diag_extra,
                )
                last_info = now
                last_debug = now
            elif (now - last_debug) >= 1.5:
                log.debug(
                    "Booster [%s] FootAGL %6.1f m | Vspd %+6.1f m/s | Hspd %5.1f m/s | Thr %3.0f%% | Err %4.1f deg | %s",
                    phase,
                    foot_agl,
                    v_up,
                    h_spd,
                    cmd_thr * 100.0,
                    err_deg,
                    diag_extra,
                )
                last_debug = now

            time.sleep(_LOOP_DT_S)
    finally:
        try:
            _restore_gimbal_limits(v, hardware)
        except Exception:
            pass
        if own_telem:
            telem.close()


# ---------------------------------------------------------------------------
# Public Booster Flight Controllers
# ---------------------------------------------------------------------------


def hop_booster_to_pad(
    ctx: FlightContext,
    pad: LandingPad | str,
    *,
    apex_alt_m: float = 3500.0,
    ascent_engines: int = 3,
    landing_engines: int = 2,
    use_flaps: bool = True,
    touchdown_speed: float = 1.5,
    leg_deploy_alt_m: float = _DEFAULT_LEG_DEPLOY_ALT_M,
    wait_comms: bool = True,
) -> Outcome:
    """Fly an autonomous Grasshopper suborbital hop from KSC Pad to `pad` using `fsw/pdg.py`.

    `apex_alt_m` is footpad height above the pad deck. Hardware handles and CoM-to-feet are resolved once
    on the pad; in flight every tick reads one telemetry snapshot (kRPC streams when available).

    Executes CLIMB -> BOOST (closed-loop impact targeting to `apex_alt_m`) -> COAST (engine
    reconfiguration, `AF-50F` drag trim, `pdg.should_start_braking`) -> BRAKING (`pdg.compute_pdg_command`
    with live drag credit + `ALR-50` leg deploy) -> TERMINAL (radar cross-checked flare & settle).
    """
    if wait_comms:
        ctx.wait_for_comms()

    target_pad = resolve_landing_pad(pad)
    v = ctx.vessel
    body = v.orbit.body
    body_frame = body.reference_frame

    if body.name.lower() != target_pad.body.lower():
        return Failed(reason=f"Pad '{target_pad.name}' is on {target_pad.body}, but vessel is at {body.name}.")

    fl_srf = v.flight(v.surface_reference_frame)
    pitch_deg = float(fl_srf.pitch)
    if pitch_deg < _MIN_PAD_PITCH_DEG:
        return Tipped(
            pitch_deg=pitch_deg,
            detail=f"Booster tilted on pad (pitch={pitch_deg:.1f} deg < {_MIN_PAD_PITCH_DEG:.0f} deg).",
        )

    radius_m = float(body.equatorial_radius)
    mu = float(body.gravitational_parameter)
    omega_vec: Vec3 = (0.0, -float(body.rotational_speed), 0.0)

    r_start: Vec3 = tuple(float(x) for x in v.position(body_frame))  # type: ignore[assignment]
    r_pad_deck = _pad_deck_vector(body, target_pad, body_frame, radius_m)
    u_pad = unit(r_pad_deck)
    r_pad_mag = norm(r_pad_deck)
    dist_m = great_circle_distance_m(r_start, r_pad_deck, radius_m)

    # Configure clean ascent hardware BEFORE lighting engines (one part scan, cached for the whole flight).
    v.control.throttle = 0.0
    hw = scan_booster_hardware(v)
    set_flaps(v, forward=False, aft=False, hardware=hw)
    selected_asc = select_landing_engines(v, count=ascent_engines)
    if not selected_asc:
        return Failed(reason="No engines found on booster for hop ascent.")
    hw.active_gimbal_engines = _filter_gimbal_engines(selected_asc)
    set_engine_gimbal_limit(hw.gimbal_engines, _GIMBAL_LIMIT_ASCENT)

    r_start_mag = norm(r_start)
    g_local = mu / max(1.0, r_start_mag * r_start_mag)
    mass_kg = max(1.0, float(v.mass))
    avail_thrust = float(v.available_thrust)
    twr = avail_thrust / (mass_kg * g_local)
    if avail_thrust <= 0.0:
        return Failed(reason="No active thrust available after selecting ascent engines.")
    if twr < _MIN_LIFTOFF_TWR:
        return Failed(
            reason=(
                f"Booster liftoff TWR {twr:.2f} with {len(selected_asc)} engine(s) too low "
                f"(require >= {_MIN_LIFTOFF_TWR:.2f}; drain upper tanks or raise ascent_engines)."
            )
        )
    if landing_engines < len(selected_asc):
        est_land_twr = twr * (max(1, int(landing_engines)) / max(1, len(selected_asc)))
        if est_land_twr < _MIN_VIABLE_SL_TWR:
            return Failed(
                reason=(
                    f"Estimated landing SL TWR {est_land_twr:.2f} with {landing_engines} engine(s) too low "
                    f"(pad mass {mass_kg / 1000.0:.1f} t; drain fuel or raise landing_engines)."
                )
            )

    # One full CoM-to-feet measurement on the pad; afterwards a single anchor position tracks CoM shift.
    com_ref_m = measure_com_to_feet_m(v)
    calibrate_anchor_to_feet(v, hw, com_ref_m)
    com_to_feet_m = com_ref_m
    v_aim_bf = scale(u_pad, -AIM_DESCENT_MS)
    climb_clear_m = min(70.0, max(35.0, 0.02 * float(apex_alt_m)))
    has_atmo = bool(getattr(body, "has_atmosphere", False))

    log.info(
        "Booster hop -> %s (%.2f km, deck %.2f m, apex %.0f m) | %d->%d engines | TWR %.2f | CoM-feet %.1f m.",
        target_pad.name,
        dist_m / 1000.0,
        target_pad.deck_alt_m,
        apex_alt_m,
        len(selected_asc),
        landing_engines,
        twr,
        com_to_feet_m,
    )
    _log_krpc_server_status(ctx)

    try:
        ctx.mj.ascent_guidance.enabled = False
        ctx.mj.landing_guidance.abort_autoland()
    except Exception:
        pass
    clear_nodes(ctx)
    set_smart_ass(ctx, "off")
    warp.stop(ctx)

    tr = None
    telem: BoosterTelemetry | None = None

    u_start_up = unit(r_start)
    phase = "CLIMB"
    legs_retracted = not _are_legs_deployed(v)
    flaps_deployed = False
    drag_k = _DEFAULT_DRAG_K
    dry_since: float | None = None
    last_info = 0.0
    last_debug = 0.0
    last_traj_poll = -999.0
    cached_coast_imp: tuple[Vec3, float] | None = None
    cmd_thr = 0.0
    sl_thrust_n = 0.0
    clock = _LoopClock()

    record_sample(ctx, "ascent", force=True, srf_frame=body_frame)
    record_event(ctx, "ascent", f"Booster Hop Liftoff ({target_pad.name})", srf_frame=body_frame)

    try:
        control = v.control
        control.sas = False
        control.rcs = False
        control.throttle = 0.0
        ap = v.auto_pilot
        _configure_booster_autopilot(ap, body_frame, target_direction=u_start_up)

        # Spool selected engines and verify live thrust before releasing clamps directly (never stage unselected engines).
        clamps = list(getattr(getattr(v, "parts", None), "launch_clamps", ()) or ())
        if clamps:
            control.throttle = 0.85
            spool_start = time.monotonic()
            thrust_min = 0.5 * avail_thrust
            live_thrust = 0.0
            spool_ok = False
            while True:
                time.sleep(0.1)
                live_thrust = float(getattr(ctx.vessel, "thrust", 0.0) or 0.0)
                if live_thrust >= thrust_min:
                    spool_ok = True
                    break
                if (time.monotonic() - spool_start) >= _CLAMP_SPOOL_TIMEOUT_S:
                    break
            if not spool_ok:
                control.throttle = 0.0
                return Failed(
                    reason=(
                        f"Engine spool failed before clamp release: thrust {live_thrust / 1000.0:.0f} kN "
                        f"< 50% of available {avail_thrust / 1000.0:.0f} kN after {_CLAMP_SPOOL_TIMEOUT_S:.1f} s (clamps held)."
                    )
                )
            for clamp in clamps:
                try:
                    clamp.release()
                except Exception:
                    pass
            log.info(
                "Verified thrust %.0f kN (>= 50%% of %.0f kN); released %d launch clamp(s) directly.",
                live_thrust / 1000.0,
                avail_thrust / 1000.0,
                len(clamps),
            )

        telem = BoosterTelemetry(ctx, v, body_frame, anchor_part=hw.anchor_part)

        while True:
            st = telem.snapshot()
            sit = st.sit
            r_bf = st.r_bf
            v_bf = st.v_bf
            cur_dir = st.dir_bf

            u_local = unit(r_bf)
            v_up = dot(v_bf, u_local)
            v_horiz_vec = sub(v_bf, scale(u_local, v_up))
            h_spd = norm(v_horiz_vec)
            spd = norm(v_bf)

            mass_now = max(1.0, st.mass)
            max_accel = st.available_thrust / mass_now
            alt_m = max(0.0, norm(r_bf) - radius_m)
            drag_accel_bf = st.drag_accel_bf
            drag_k = _update_drag_k(drag_k, drag_accel_bf, spd, alt_m)

            com_to_feet_m = track_com_to_feet_m(st.anchor_pos, hw.anchor_to_feet_m, com_ref_m)
            r_aim_bf = scale(u_pad, r_pad_mag + com_to_feet_m + AIM_ALT_M)
            foot_agl = compute_effective_foot_agl(r_bf, r_pad_deck, com_to_feet_m, st.radar_m, target_pad.apron_radius_m)
            now = time.monotonic()
            clock.tick(st.ut, now, phase)
            last_cmd_thr = cmd_thr

            if phase == "COAST" and sit in ("landed", "splashed"):
                control.throttle = 0.0
                return Failed(reason=f"Unexpected ground contact during booster COAST ({target_pad.name}).")

            err_deg = 0.0
            diag_extra = ""

            if phase == "CLIMB":
                ap.target_direction = u_start_up
                gated_thr, err_deg = alignment_gate(cur_dir, u_start_up, 1.0, max_err_deg=30.0)
                control.throttle = gated_thr
                cmd_thr = gated_thr

                if not legs_retracted and foot_agl > 20.0:
                    deploy_landing_legs(v, deployed=False, hardware=hw)
                    legs_retracted = True

                h_rise = norm(r_bf) - r_start_mag
                if h_rise >= climb_clear_m and v_up >= 10.0:
                    phase = "BOOST"
                    log.info("Booster CLIMB -> BOOST (rise %.0f m, Vspd %+.1f m/s).", h_rise, v_up)
                    record_event(ctx, "ascent", "Booster Hop Boost", srf_frame=body_frame)
                diag_extra = f"rise={h_rise:.0f}m"

            elif phase == "BOOST":
                cmd_dir, raw_thr, dv_rem = compute_booster_hop_boost_command(
                    r_bf,
                    v_bf,
                    r_pad_deck,
                    mu,
                    omega_vec,
                    max_accel,
                    apex_alt_m,
                    drag_accel_bf=drag_accel_bf,
                    drag_k=drag_k,
                    radius_m=radius_m,
                    com_to_feet_m=com_to_feet_m,
                )
                ap.target_direction = cmd_dir
                gated_thr, err_deg = alignment_gate(
                    cur_dir,
                    cmd_dir,
                    raw_thr,
                    max_err_deg=_BOOST_ABORT_ERR_DEG,
                    min_gimbal_throttle=_BOOST_MIN_THROTTLE,
                    u_up=u_local,
                )
                foot_above_pad_now = (norm(r_bf) - r_pad_mag) - com_to_feet_m
                meco_reason = None
                if raw_thr <= 0.0:
                    meco_reason = "MECO"
                elif v_up <= 0.0:
                    meco_reason = f"Vspd <= 0 ({v_up:+.1f} m/s)"
                elif foot_above_pad_now >= apex_alt_m:
                    meco_reason = f"apex reached ({foot_above_pad_now:.0f} m)"
                elif err_deg > _BOOST_ABORT_ERR_DEG:
                    meco_reason = f"attitude guard (Err {err_deg:.1f} deg > {_BOOST_ABORT_ERR_DEG:.0f} deg)"
                if meco_reason is not None:
                    control.throttle = 0.0
                    cmd_thr = 0.0
                    control.rcs = True
                    active_land, _sl_twr = _select_landing_engines_for_twr(
                        v, body, landing_engines, mass_now * g_local, label="Post-MECO"
                    )
                    hw.active_gimbal_engines = _filter_gimbal_engines(active_land)
                    parts_post_meco = _count_parts(v)
                    if parts_post_meco > 0:
                        hw.part_count = parts_post_meco
                    sl_thrust_n = _landing_available_thrust(v, body)
                    tr = _configure_booster_trajectories(
                        ctx, body, target_pad, r_pad_deck, body_frame, entry_mode="tail_first"
                    )
                    last_traj_poll = -999.0
                    cached_coast_imp = None
                    phase = "COAST"
                    log.info(
                        "Booster BOOST -> COAST (%s, Alt %.0f m, Vspd %+.1f m/s, Hspd %.1f m/s, %d landing engines).",
                        meco_reason,
                        foot_agl,
                        v_up,
                        h_spd,
                        len(active_land),
                    )
                    record_sample(ctx, "coast", force=True, srf_frame=body_frame)
                    record_event(ctx, "coast", "Booster Hop MECO", srf_frame=body_frame)
                    clock.reset()
                    continue
                cmd_thr = max(_BOOST_MIN_THROTTLE, gated_thr)
                control.throttle = cmd_thr
                diag_extra = f"dv_rem={dv_rem:.1f}m/s"

            elif phase == "COAST":
                # Match COAST drag/thrust/tilt model to BRAKING so ignition has zero t_go cliff.
                drag_frac = _DRAG_CREDIT_OPEN_FLAPS_FRAC if flaps_deployed else _DRAG_CREDIT_FRAC
                drag_eff_bf = scale(drag_accel_bf, drag_frac)
                max_accel_brake = _blend_braking_thrust(st.available_thrust, sl_thrust_n, has_atmo) / mass_now
                lead_s = clock.lead_time_s()
                ignite, pdg_dir, thr_prev, t_go_opt, _ = should_start_braking(
                    r_bf,
                    v_bf,
                    r_aim_bf,
                    v_aim_bf,
                    mu,
                    omega_vec,
                    max_accel_brake,
                    drag_accel_bf=drag_eff_bf,
                    max_tilt_deg=compute_booster_braking_tilt_deg(foot_agl),
                    lead_time_s=lead_s,
                    net_reserve_frac=_NET_DECEL_RESERVE_FRAC,
                    pnr_guard_s=lead_s + _PNR_GUARD_EXTRA_S,
                )
                _, _, trig_frac = adaptive_pdg_limits(
                    max_accel_brake, g_local, net_reserve_frac=_NET_DECEL_RESERVE_FRAC
                )
                if v_up < -1.0 and ignite:
                    # Same-tick ignition: attitude + throttle are on the wire before any housekeeping.
                    thr0 = _command_ignition(ap, control, cur_dir, pdg_dir, max(trig_frac, thr_prev), u_local)
                    log.info(
                        "Booster COAST -> BRAKING (FootAGL %.0f m, Vspd %+.1f m/s, Hspd %.1f m/s, t_go %.1f s) "
                        "| ignition thr %.0f%% lead %.2f s.",
                        foot_agl,
                        v_up,
                        h_spd,
                        t_go_opt,
                        thr0 * 100.0,
                        lead_s,
                    )
                    return _run_powered_descent(
                        ctx,
                        target_pad,
                        r_pad_deck=r_pad_deck,
                        mu=mu,
                        omega_vec=omega_vec,
                        body_frame=body_frame,
                        touchdown_speed=touchdown_speed,
                        leg_deploy_alt_m=leg_deploy_alt_m,
                        initial_t_go=t_go_opt,
                        legs_deployed=False,
                        flaps_stowed=not flaps_deployed,
                        hardware=hw,
                        telem=telem,
                        ignition_throttle=thr0,
                    )

                if cmd_thr != 0.0:
                    control.throttle = 0.0
                    cmd_thr = 0.0
                if use_flaps and not flaps_deployed and v_up <= 15.0:
                    set_flaps(v, forward=True, aft=False, hardware=hw)
                    flaps_deployed = True

                prealign_thresh = max(0.55, trig_frac - 0.12)
                prealign = thr_prev >= prealign_thresh or _pnr_prealign_due(
                    foot_agl, v_up, g_local, drag_eff_bf, u_local, max_accel_brake, lead_s
                )
                if v_up > 15.0:
                    # Climbing post-MECO with stowed flaps: fly zero-AoA surface prograde up to apex.
                    cmd_dir = unit(v_bf, fallback=u_local)
                elif v_up < -5.0 and not prealign:
                    if (now - last_traj_poll) >= _TRAJ_POLL_INTERVAL_S:
                        cached_coast_imp = _query_booster_impact(
                            tr,
                            ctx,
                            body_frame,
                            r_bf,
                            v_bf,
                            mu,
                            omega_vec,
                            r_pad_mag,
                            drag_k=drag_k,
                            radius_m=radius_m,
                        )
                        last_traj_poll = now
                    cmd_dir = compute_tail_first_aero_direction(
                        r_bf,
                        v_bf,
                        r_pad_deck,
                        cached_coast_imp[0] if cached_coast_imp is not None else None,
                    )
                else:
                    cmd_dir = pdg_dir if v_up < 0.0 else u_local
                ap.target_direction = cmd_dir
                _, err_deg = alignment_gate(cur_dir, cmd_dir, 0.0)
                diag_extra = f"t_go={t_go_opt:.1f}s thr_p={thr_prev:.2f}"

            # Recorder runs after this tick's guidance writes so it can never delay a command.
            record_sample(ctx, "ascent" if phase in ("CLIMB", "BOOST") else "coast", srf_frame=body_frame)

            if last_cmd_thr > 0.05 and st.thrust < 0.1:
                if dry_since is None:
                    dry_since = now
                elif (now - dry_since) >= 1.5:
                    return BurnedOut(detail=f"Booster engine burnout during {phase} at {foot_agl:.0f} m AGL.")
            else:
                dry_since = None

            if (now - last_info) >= 10.0:
                log.info(
                    "Booster [%s]: FootAGL %.0f m | Vspd %+.1f m/s | Hspd %.1f m/s | Err %.1f deg | %s",
                    phase,
                    foot_agl,
                    v_up,
                    h_spd,
                    err_deg,
                    diag_extra,
                )
                last_info = now
                last_debug = now
            elif (now - last_debug) >= 1.5:
                log.debug(
                    "Booster [%s] FootAGL %6.1f m | Vspd %+6.1f m/s | Hspd %5.1f m/s | Thr %3.0f%% | Err %4.1f deg | %s",
                    phase,
                    foot_agl,
                    v_up,
                    h_spd,
                    cmd_thr * 100.0,
                    err_deg,
                    diag_extra,
                )
                last_debug = now

            time.sleep(_LOOP_DT_S)
    except KeyboardInterrupt:
        log.warning("KeyboardInterrupt — disarming booster hop controller.")
        raise
    finally:
        if telem is not None:
            telem.close()
        _disarm_booster(ctx, tr, body_frame, hardware=hw)


def land_booster_at_pad(
    ctx: FlightContext,
    pad: LandingPad | str,
    *,
    landing_engines: int = 2,
    entry_mode: str = "tail_first",
    touchdown_speed: float = 1.5,
    leg_deploy_alt_m: float = _DEFAULT_LEG_DEPLOY_ALT_M,
    wait_comms: bool = True,
) -> Outcome:
    """Fly atmospheric booster descent and propulsive KSC pad landing via `fsw/pdg.py`.

    Holds tail-first `AF-50F` drag (or optional `belly_flop` flip) with `KRPC.Trajectories` /
    RK4 slight-AoA impact steering, handles uncrewed plasma blackout via stock SAS retrograde,
    and hands off seamlessly into `fsw/pdg.py` suicide burn and `ALR-50` touchdown.
    """
    if wait_comms:
        ctx.wait_for_comms()

    mode = entry_mode.strip().lower()
    if mode not in ("tail_first", "belly_flop"):
        return Failed(reason=f"Unknown entry_mode '{entry_mode}' (expected 'tail_first' or 'belly_flop').")

    target_pad = resolve_landing_pad(pad)
    v = ctx.vessel
    body = v.orbit.body
    body_frame = body.reference_frame

    if body.name.lower() != target_pad.body.lower():
        return Failed(reason=f"Pad '{target_pad.name}' is on {target_pad.body}, but vessel is at {body.name}.")

    radius_m = float(body.equatorial_radius)
    mu = float(body.gravitational_parameter)
    omega_vec: Vec3 = (0.0, -float(body.rotational_speed), 0.0)
    r_pad_deck = _pad_deck_vector(body, target_pad, body_frame, radius_m)
    u_pad = unit(r_pad_deck)
    r_pad_mag = norm(r_pad_deck)

    try:
        ctx.mj.ascent_guidance.enabled = False
        ctx.mj.landing_guidance.abort_autoland()
    except Exception:
        pass
    clear_nodes(ctx)
    set_smart_ass(ctx, "off")
    warp.stop(ctx)

    fl_init = v.flight(body_frame)
    alt_km_init = float(fl_init.mean_altitude) / 1000.0
    if alt_km_init > 72.0:
        pe_km = float(v.orbit.periapsis_altitude) / 1000.0
        if pe_km >= 70.0:
            return Failed(reason=f"Booster Pe {pe_km:.1f} km >= 70.0 km — deorbit before atmospheric landing.")
        if getattr(ctx, "autowarp", True):
            warp.warp_to_altitude(ctx, 72.0, falling=True, lead_s=10.0)

    v = ctx.vessel
    v.control.throttle = 0.0
    g_surface = mu / max(1.0, radius_m * radius_m)
    selected_land, sl_twr = _select_landing_engines_for_twr(
        v, body, landing_engines, max(1.0, float(v.mass)) * g_surface, label="Pre-entry"
    )
    if not selected_land:
        return Failed(reason="No engines found on booster for propulsive landing.")
    if float(v.available_thrust) <= 0.0:
        return Failed(reason="No active thrust available on selected landing engines.")
    if sl_twr < _MIN_VIABLE_SL_TWR:
        return Failed(
            reason=(
                f"Landing SL TWR {sl_twr:.2f} with {len(selected_land)} engine(s) too low for a propulsive "
                f"landing (require >= {_MIN_VIABLE_SL_TWR:.2f}; target >= {_MIN_LANDING_SL_TWR:.2f})."
            )
        )
    sl_thrust_n = _landing_available_thrust(v, body)
    has_atmo = bool(getattr(body, "has_atmosphere", False))

    # One part scan + one CoM-to-feet measurement before entry; everything in flight uses cached handles.
    hw = scan_booster_hardware(v)
    set_engine_gimbal_limit(hw.gimbal_engines, _GIMBAL_LIMIT_ASCENT)
    deploy_landing_legs(v, deployed=False, hardware=hw)
    set_flaps(v, forward=False, aft=False, hardware=hw)

    com_ref_m = measure_com_to_feet_m(v, legs_deployed=False)
    calibrate_anchor_to_feet(v, hw, com_ref_m)
    com_to_feet_m = com_ref_m
    v_aim_bf = scale(u_pad, -AIM_DESCENT_MS)

    tr = _configure_booster_trajectories(ctx, body, target_pad, r_pad_deck, body_frame, entry_mode=mode)

    log.info(
        "Booster atmospheric landing -> %s (%s, %d engines, CoM-feet %.1f m, Alt %.1f km).",
        target_pad.name,
        mode,
        len(selected_land),
        com_to_feet_m,
        float(v.flight(body_frame).mean_altitude) / 1000.0,
    )

    _log_krpc_server_status(ctx)

    in_blackout_sas = False
    flaps_state: tuple[bool, bool] = (False, False)
    drag_k = _DEFAULT_DRAG_K
    last_info = 0.0
    last_debug = 0.0
    last_traj_poll = -999.0
    cached_entry_dir: Vec3 | None = None
    telem: BoosterTelemetry | None = None
    rcs_on = False
    err_deg = 0.0
    has_link = True
    signal: float | None = None
    signal_ref = 0.0
    crew_count = int(getattr(v, "crew_count", 0) or 0)
    clock = _LoopClock()

    record_sample(ctx, "reentry", force=True, srf_frame=body_frame)
    record_event(ctx, "reentry", f"Booster Entry ({target_pad.name}, {mode})", srf_frame=body_frame)

    try:
        control = v.control
        control.sas = False
        control.rcs = False
        control.throttle = 0.0
        ap = v.auto_pilot
        _configure_booster_autopilot(ap, body_frame)

        telem = BoosterTelemetry(
            ctx, v, body_frame, anchor_part=hw.anchor_part, thermal_parts=hw.thermal_parts, want_q=True
        )

        while True:
            st = telem.snapshot()
            sit = st.sit
            r_bf = st.r_bf
            v_bf = st.v_bf
            cur_dir = st.dir_bf

            if sit in ("landed", "splashed"):
                control.throttle = 0.0
                return Failed(reason=f"Unexpected ground contact during atmospheric descent ({sit}).")

            u_local = unit(r_bf)
            v_up = dot(v_bf, u_local)
            h_spd = norm(sub(v_bf, scale(u_local, v_up)))
            spd = norm(v_bf)
            alt_m = max(0.0, norm(r_bf) - radius_m)
            alt_km = alt_m / 1000.0
            mass_now = max(1.0, st.mass)
            drag_accel_bf = st.drag_accel_bf
            drag_k = _update_drag_k(drag_k, drag_accel_bf, spd, alt_m)
            peak_skin_k = st.skin_k
            q_pa = st.q_pa
            if q_pa is None:
                q_pa = 0.5 * 1.225 * math.exp(-alt_m / _KERBIN_SCALE_HEIGHT_M) * spd * spd

            com_to_feet_m = track_com_to_feet_m(st.anchor_pos, hw.anchor_to_feet_m, com_ref_m)
            r_aim_bf = scale(u_pad, r_pad_mag + com_to_feet_m + AIM_ALT_M)
            foot_agl = compute_effective_foot_agl(r_bf, r_pad_deck, com_to_feet_m, st.radar_m, target_pad.apron_radius_m)
            now = time.monotonic()
            clock.tick(st.ut, now, "ENTRY")

            # CommNet is only polled where plasma blackout is possible (or while SAS holds attitude).
            if in_blackout_sas or alt_km >= _BLACKOUT_MIN_ALT_KM - 5.0:
                has_link = _has_control_link(v)
                signal = _read_signal_strength(v)
                if has_link and signal is not None:
                    signal_ref = max(signal_ref, signal)
            else:
                has_link = True
                signal = None

            # Flap configuration: decoupled from blackout SAS so AF-50F always deploys at <= 50 km while link is alive.
            if has_link:
                if alt_km <= 50.0 and peak_skin_k < _MAX_ENTRY_FLAP_SKIN_K:
                    if mode == "belly_flop" and foot_agl > 2000.0:
                        want_flaps = (True, True)
                    else:
                        want_flaps = (True, False)
                else:
                    want_flaps = (False, False)
                if want_flaps != flaps_state:
                    set_flaps(v, forward=want_flaps[0], aft=want_flaps[1], hardware=hw)
                    flaps_state = want_flaps

            # Uncrewed plasma blackout guard: pre-arm stock SAS retrograde while the link is still alive.
            if not in_blackout_sas and should_prearm_blackout_sas(
                crew_count=crew_count,
                alt_km=alt_km,
                speed_ms=spd,
                has_link=has_link,
                signal_strength=signal,
                signal_ref=signal_ref,
                skin_k=peak_skin_k,
            ):
                ap.engaged = False
                control.sas = True
                try:
                    control.sas_mode = ctx.sc.SASMode.retrograde
                except Exception:
                    pass
                in_blackout_sas = True
                log.info(
                    "Plasma blackout %s (Alt %.1f km, %.0f m/s) — holding stock SAS retrograde.",
                    "pre-armed on signal/thermal onset" if has_link else "link lost",
                    alt_km,
                    spd,
                )
                record_event(ctx, "reentry", "Booster Blackout SAS", srf_frame=body_frame)
            elif in_blackout_sas and blackout_sas_cleared(
                alt_km=alt_km,
                speed_ms=spd,
                has_link=has_link,
                signal_strength=signal,
                signal_ref=signal_ref,
                skin_k=peak_skin_k,
            ):
                control.sas = False
                _configure_booster_autopilot(ap, body_frame)
                in_blackout_sas = False
                log.info("Plasma blackout cleared (Alt %.1f km, %.0f m/s) — resuming autopilot.", alt_km, spd)

            # RCS assist while unpowered: reaction wheels alone cannot steer the booster at low dynamic pressure.
            want_rcs = True if in_blackout_sas else entry_rcs_wanted(q_pa, err_deg, rcs_on)
            if want_rcs != rcs_on:
                try:
                    control.rcs = want_rcs
                except Exception:
                    pass
                rcs_on = want_rcs

            # Evaluate PDG suicide-burn ignition once in the lower atmosphere and descending.
            thr_prev = 0.0
            t_go_opt = 0.0
            prealign = False
            pdg_dir = unit(scale(v_bf, -1.0), fallback=u_local)
            if not in_blackout_sas and foot_agl <= 15_000.0 and v_up < -1.0:
                drag_frac = _DRAG_CREDIT_OPEN_FLAPS_FRAC if any(flaps_state) else _DRAG_CREDIT_FRAC
                drag_eff_bf = scale(drag_accel_bf, drag_frac)
                max_accel_brake = _blend_braking_thrust(st.available_thrust, sl_thrust_n, has_atmo) / mass_now
                g_now = mu / max(1.0, norm(r_bf) * norm(r_bf))
                _, _, trig_frac = adaptive_pdg_limits(max_accel_brake, g_now, net_reserve_frac=_NET_DECEL_RESERVE_FRAC)
                lead_s = clock.lead_time_s()
                ignite, pdg_dir, thr_prev, t_go_opt, _ = should_start_braking(
                    r_bf,
                    v_bf,
                    r_aim_bf,
                    v_aim_bf,
                    mu,
                    omega_vec,
                    max_accel_brake,
                    drag_accel_bf=drag_eff_bf,
                    max_tilt_deg=compute_booster_braking_tilt_deg(foot_agl),
                    lead_time_s=lead_s,
                    net_reserve_frac=_NET_DECEL_RESERVE_FRAC,
                    pnr_guard_s=lead_s + _PNR_GUARD_EXTRA_S,
                )
                prealign = thr_prev >= max(0.55, trig_frac - 0.12) or _pnr_prealign_due(
                    foot_agl, v_up, g_now, drag_eff_bf, u_local, max_accel_brake, lead_s
                )
                if ignite:
                    # Same-tick ignition: attitude + throttle are on the wire before any housekeeping.
                    thr0 = _command_ignition(ap, control, cur_dir, pdg_dir, max(trig_frac, thr_prev), u_local)
                    if mode == "belly_flop" and flaps_state[1]:
                        set_flaps(v, forward=True, aft=False, hardware=hw)
                        flaps_state = (True, False)
                    log.info(
                        "Booster ENTRY -> BRAKING (FootAGL %.0f m, Vspd %+.1f m/s, Hspd %.1f m/s, t_go %.1f s) "
                        "| ignition thr %.0f%% lead %.2f s.",
                        foot_agl,
                        v_up,
                        h_spd,
                        t_go_opt,
                        thr0 * 100.0,
                        lead_s,
                    )
                    return _run_powered_descent(
                        ctx,
                        target_pad,
                        r_pad_deck=r_pad_deck,
                        mu=mu,
                        omega_vec=omega_vec,
                        body_frame=body_frame,
                        touchdown_speed=touchdown_speed,
                        leg_deploy_alt_m=leg_deploy_alt_m,
                        initial_t_go=t_go_opt,
                        legs_deployed=False,
                        flaps_stowed=(flaps_state == (False, False)),
                        hardware=hw,
                        telem=telem,
                        ignition_throttle=thr0,
                    )

            err_deg = 0.0
            if not in_blackout_sas:
                if prealign and foot_agl <= 15_000.0:
                    cmd_dir = pdg_dir
                else:
                    if cached_entry_dir is None or (now - last_traj_poll) >= _TRAJ_POLL_INTERVAL_S:
                        polled_dir = None
                        if tr is not None and alt_km <= 55.0:
                            try:
                                corr = tr.corrected_direction(body_frame)
                                if isinstance(corr, (list, tuple)) and len(corr) == 3:
                                    c_vec = unit((float(corr[0]), float(corr[1]), float(corr[2])))
                                    u_retro = unit(scale(v_bf, -1.0), fallback=u_local)
                                    if mode == "belly_flop" or dot(c_vec, u_retro) >= math.cos(math.radians(15.0)):
                                        polled_dir = c_vec
                            except Exception:
                                polled_dir = None
                        if polled_dir is None:
                            imp = _query_booster_impact(
                                tr,
                                ctx,
                                body_frame,
                                r_bf,
                                v_bf,
                                mu,
                                omega_vec,
                                r_pad_mag,
                                drag_k=drag_k,
                                radius_m=radius_m,
                            )
                            polled_dir = compute_tail_first_aero_direction(
                                r_bf,
                                v_bf,
                                r_pad_deck,
                                imp[0] if imp is not None else None,
                                max_aoa_deg=12.0,
                            )
                        cached_entry_dir = polled_dir
                        last_traj_poll = now
                    cmd_dir = cached_entry_dir
                ap.target_direction = cmd_dir
                _, err_deg = alignment_gate(cur_dir, cmd_dir, 0.0)

            # Recorder runs after this tick's guidance writes so it can never delay a command.
            record_sample(ctx, "reentry" if alt_km > 15.0 else "landing", srf_frame=body_frame)

            if (now - last_info) >= 10.0:
                log.info(
                    "Booster [ENTRY]: Alt %.1f km | Vspd %+.1f m/s | Hspd %.1f m/s | Skin %.0f K | ThrPrev %.2f",
                    alt_km,
                    v_up,
                    h_spd,
                    peak_skin_k,
                    thr_prev,
                )
                last_info = now
                last_debug = now
            elif (now - last_debug) >= 2.0:
                log.debug(
                    "Booster [ENTRY] Alt %5.1f km | Vspd %+6.1f m/s | Hspd %5.1f m/s | Skin %4.0f K | Err %4.1f deg | t_go=%.1fs",
                    alt_km,
                    v_up,
                    h_spd,
                    peak_skin_k,
                    err_deg,
                    t_go_opt,
                )
                last_debug = now

            time.sleep(_LOOP_DT_S)
    except KeyboardInterrupt:
        log.warning("KeyboardInterrupt — disarming booster atmospheric landing controller.")
        raise
    finally:
        if telem is not None:
            telem.close()
        _disarm_booster(ctx, tr, body_frame, hardware=hw)
