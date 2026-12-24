"""Gen-3 reusable VTVL booster landing & Grasshopper hop controller over `fsw/pdg.py`."""

from __future__ import annotations

import itertools
import math
import time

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
    compute_terminal_command,
    dot,
    effective_gravity_bf,
    great_circle_distance_m,
    norm,
    scale,
    should_start_braking,
    sub,
    unit,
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
_DRAG_CREDIT_OPEN_FLAPS_FRAC = 0.12
_BOOST_MAX_TILT_DEG = 15.0
_BOOST_AOA_SPEED_MS = 60.0
_BOOST_MAX_AOA_DEG = 5.0
_BOOST_ZERO_HORIZ_DV_MS = 25.0
_BOOST_MIN_GIMBAL_THROTTLE = 0.25
_BOOST_MAX_ERR_DEG = 45.0
_BRAKING_MAX_TILT_DEG = 25.0
_TERMINAL_HORIZ_GAIN = 0.40
_TERMINAL_MAX_TILT_DEG = 6.0
_TERMINAL_TAPER_HIGH_M = 8.0
_TERMINAL_VERTICAL_AGL_M = 3.0
_ENGINE_NOZZLE_OFFSET_M = 1.50
_KERBIN_SCALE_HEIGHT_M = 5600.0
_DEFAULT_DRAG_K = 1.6e-4
_MAX_ENTRY_FLAP_SKIN_K = 2200.0
_TAIL_FIRST_ANGLES = (180.0, 180.0, 180.0, 180.0)
_BELLY_FLOP_ANGLES = (90.0, 90.0, 90.0, 180.0)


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
    """Idempotently deploy or retract one `ModuleAeroSurface` flap part; return True if changed."""
    cs = getattr(part, "control_surface", None)
    if cs is not None:
        try:
            if getattr(cs, "deflection_override", False):
                cs.deflection_override = False
            if bool(cs.deployed) != want:
                cs.deployed = want
                return True
            return False
        except Exception:
            pass

    for mod in getattr(part, "modules", ()) or ():
        if getattr(mod, "name", None) != "ModuleAeroSurface":
            continue
        deploy_field = None
        for fld in getattr(mod, "field_list", ()) or ():
            if str(getattr(fld, "name", "") or "").lower() == "deploy":
                deploy_field = fld
                try:
                    if bool(fld.bool_value) == want:
                        return False
                except Exception:
                    pass
                break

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
    return False


def set_flaps(vessel, *, forward: bool = False, aft: bool = False) -> int:
    """Control `oops-af-*-fwd-*` and `oops-af-*-aft-*` `ModuleAeroSurface` aero flaps independently."""
    changed = 0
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


def deploy_landing_legs(vessel, deployed: bool = True) -> int:
    """Deploy or retract landing legs; drives `oops-alr-*` strictly via PAW events without touching Gear."""
    want = bool(deployed)
    changed = 0

    alr_parts = [
        p
        for p in (getattr(getattr(vessel, "parts", None), "all", ()) or ())
        if str(getattr(p, "name", "") or "").lower().startswith("oops-alr-")
    ]

    if alr_parts:
        # ALR parts bind ToggleAction to Gear while KSP spawns with gear=True; never toggle Gear here.
        target_verb = "deploy" if want else "retract"
        for part in alr_parts:
            for mod in getattr(part, "modules", ()) or ():
                if getattr(mod, "name", None) != "ModuleAnimateGeneric":
                    continue
                for ev in getattr(mod, "event_list", ()) or ():
                    gui = str(getattr(ev, "gui_name", "") or "").lower()
                    if getattr(ev, "active", False) and target_verb in gui:
                        ev.trigger()
                        changed += 1
                        break
    else:
        try:
            cur_gear = bool(vessel.control.gear)
            if cur_gear != want:
                vessel.control.gear = want
                changed += 1
        except Exception:
            pass

    for leg in getattr(getattr(vessel, "parts", None), "legs", ()) or ():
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


def compute_booster_terminal_tilt_deg(foot_agl: float) -> float:
    """Return booster terminal max tilt (deg): 6 deg above 8 m, linear taper to 0 deg at <= 3 m AGL."""
    h = float(foot_agl)
    if h <= _TERMINAL_VERTICAL_AGL_M:
        return 0.0
    if h >= _TERMINAL_TAPER_HIGH_M:
        return _TERMINAL_MAX_TILT_DEG
    frac = (h - _TERMINAL_VERTICAL_AGL_M) / (_TERMINAL_TAPER_HIGH_M - _TERMINAL_VERTICAL_AGL_M)
    return _TERMINAL_MAX_TILT_DEG * frac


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


def compute_effective_foot_agl(
    r_bf: Vec3,
    r_pad_deck_bf: Vec3,
    com_to_feet_m: float,
    radar_m: float | None,
    apron_radius_m: float,
) -> float:
    """Return footpad altitude above pad deck, cross-checked against live radar over the pad apron."""
    r_pad_mag = norm(r_pad_deck_bf)
    u_pad = unit(r_pad_deck_bf)
    geom_foot_agl = (norm(r_bf) - r_pad_mag) - com_to_feet_m

    if radar_m is not None and math.isfinite(radar_m):
        radar_foot_agl = radar_m - com_to_feet_m
        diff = sub(r_bf, r_pad_deck_bf)
        horiz_dist = norm(sub(diff, scale(u_pad, dot(diff, u_pad))))
        if horiz_dist <= apron_radius_m * 1.25 and geom_foot_agl < 120.0:
            if abs(radar_foot_agl - geom_foot_agl) <= 10.0:
                return max(0.0, radar_foot_agl)
            return max(0.0, min(geom_foot_agl, radar_foot_agl))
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
) -> tuple[Vec3, float, float]:
    """Compute Grasshopper boost `(thrust_dir, throttle, dv_rem)` targeting `apex_alt_m` & pad impact."""
    u_local = unit(r_bf)
    r_pad_mag = norm(r_pad_deck_bf)
    h_above_pad = norm(r_bf) - r_pad_mag
    v_up = dot(v_bf, u_local)
    spd = norm(v_bf)
    g_eff = effective_gravity_bf(r_bf, v_bf, mu, omega_vec)
    g_mag = norm(g_eff)

    drag_up_decel = max(0.0, -dot(drag_accel_bf, u_local))
    g_up_eff = g_mag + 0.40 * drag_up_decel
    dh_rem = max(0.0, float(apex_alt_m) - h_above_pad)
    v_up_req = math.sqrt(2.0 * g_up_eff * dh_rem)
    dv_up = v_up_req - v_up

    # Always predict impact from the projected post-boost state via RK4 so BOOST stays smooth through MECO.
    _ = (r_imp_bf, t_imp_s)
    v_proj = add(v_bf, scale(u_local, max(0.0, dv_up)))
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
        t_est = max(8.0, v_up_req / max(1.0, g_up_eff) + math.sqrt(2.0 * max(100.0, apex_alt_m) / max(1.0, g_mag)))
        imp_pos = add(r_bf, scale(sub(v_bf, scale(u_local, v_up)), t_est))
        imp_t = t_est

    t_burn_est = max(0.0, dv_up / max(1.0, max_accel - g_mag))
    t_horiz = max(4.0, imp_t + 0.5 * t_burn_est)

    miss_vec = sub(r_pad_deck_bf, imp_pos)
    miss_h = sub(miss_vec, scale(u_local, dot(miss_vec, u_local)))
    dv_h = scale(miss_h, 1.0 / max(4.0, t_horiz * 0.90))
    dv_rem_raw = norm(add(scale(u_local, max(0.0, dv_up)), dv_h))

    # Zero lateral command in the final 25 m/s so MECO hits cleanly at AoA ~ 0 deg without late side-snaps.
    in_meco_align = dv_up < _BOOST_ZERO_HORIZ_DV_MS or dv_rem_raw < _BOOST_ZERO_HORIZ_DV_MS
    if in_meco_align:
        dv_h = (0.0, 0.0, 0.0)
    dv_h_mag = norm(dv_h)

    dv_vec = add(scale(u_local, max(0.0, dv_up)), dv_h)
    dv_rem = norm(dv_vec)

    if h_above_pad >= apex_alt_m or dv_up <= -5.0 or (dv_up <= 1.0 and dv_h_mag <= 3.5):
        meco_dir = unit(v_bf, fallback=u_local) if spd > _BOOST_AOA_SPEED_MS else u_local
        return (meco_dir, 0.0, dv_rem)

    if in_meco_align and spd > _BOOST_AOA_SPEED_MS:
        cmd_dir = unit(v_bf, fallback=u_local)
    else:
        t_b = max(1.2, t_burn_est)
        a_up_cmd = max(0.35 * g_mag, g_mag + max(0.0, dv_up) / t_b)
        a_h_cmd = scale(dv_h, 1.0 / t_b)
        a_h_lim = a_up_cmd * math.tan(math.radians(max_tilt_deg))
        a_h_n = norm(a_h_cmd)
        if a_h_n > a_h_lim and a_h_n > 1e-6:
            a_h_cmd = scale(a_h_cmd, a_h_lim / a_h_n)
        cmd_dir = unit(add(scale(u_local, a_up_cmd), a_h_cmd), fallback=u_local)
        if spd > _BOOST_AOA_SPEED_MS:
            cmd_dir = _clamp_angle_to_ref(cmd_dir, unit(v_bf, fallback=u_local), _BOOST_MAX_AOA_DEG)

    taper_dv = 18.0
    if dv_rem < taper_dv:
        throttle = max(_BOOST_MIN_GIMBAL_THROTTLE, min(1.0, dv_rem / taper_dv))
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


def _peak_skin_temp_k(vessel) -> float:
    """Return peak part skin temperature (K) across the active vessel."""
    return max(
        (float(getattr(p, "skin_temperature", 0.0) or 0.0) for p in (getattr(vessel.parts, "all", ()) or ())),
        default=0.0,
    )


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


def _pad_deck_vector(body, pad: LandingPad, body_frame, radius_m: float) -> Vec3:
    """Return body-fixed vector to `pad` at surveyed concrete `deck_alt_m` (not `surface_height`)."""
    raw = body.surface_position(pad.lat, pad.lon, body_frame)
    u_pad = unit((float(raw[0]), float(raw[1]), float(raw[2])))
    return scale(u_pad, radius_m + float(pad.deck_alt_m))


def _disarm_booster(ctx: FlightContext, tr, body_frame) -> None:
    """Safely cut throttle, disengage autopilot, stow flaps, disable Trajectories polling, and stop warp."""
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
        ctx.vessel.auto_pilot.engaged = False
    except Exception:
        pass
    try:
        set_flaps(ctx.vessel, forward=False, aft=False)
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
) -> Outcome:
    """Execute shared BRAKING (ZEM/ZEV PDG) -> TERMINAL flare -> touchdown & settle on `pad`."""
    v = ctx.vessel
    ap = v.auto_pilot
    u_pad = unit(r_pad_deck)
    r_pad_mag = norm(r_pad_deck)
    com_to_feet_m = measure_com_to_feet_m(v, legs_deployed=legs_deployed)
    r_tgt_com = scale(u_pad, r_pad_mag + com_to_feet_m)
    r_aim_bf = add(r_tgt_com, scale(u_pad, AIM_ALT_M))
    v_aim_bf = scale(u_pad, -AIM_DESCENT_MS)

    # Stow upper aero flaps immediately on ignition and disable RCS during powered BRAKING (gimbals fly).
    if not flaps_stowed:
        set_flaps(v, forward=False, aft=False)
        flaps_stowed = True
    try:
        v.control.rcs = False
    except Exception:
        pass

    phase = "BRAKING"
    t_go_prev = initial_t_go
    dry_since: float | None = None
    last_info = 0.0
    last_debug = 0.0
    last_com_refresh = time.monotonic()

    record_sample(ctx, "landing", force=True, srf_frame=body_frame)
    record_event(ctx, "landing", f"Booster Suicide Burn ({pad.name})", srf_frame=body_frame)

    while True:
        v = ctx.vessel
        sit = v.situation.name
        fl = v.flight(body_frame)
        r_bf: Vec3 = tuple(float(x) for x in v.position(body_frame))  # type: ignore[assignment]
        v_bf: Vec3 = tuple(float(x) for x in v.velocity(body_frame))  # type: ignore[assignment]
        cur_dir: Vec3 = tuple(float(x) for x in v.direction(body_frame))  # type: ignore[assignment]

        now = time.monotonic()
        if (now - last_com_refresh) >= 1.0:
            com_to_feet_m = measure_com_to_feet_m(v, legs_deployed=legs_deployed)
            r_tgt_com = scale(u_pad, r_pad_mag + com_to_feet_m)
            r_aim_bf = add(r_tgt_com, scale(u_pad, AIM_ALT_M))
            last_com_refresh = now

        radar_raw = getattr(fl, "surface_altitude", None)
        radar_m = float(radar_raw) if isinstance(radar_raw, (int, float)) and not isinstance(radar_raw, bool) else None
        foot_agl = compute_effective_foot_agl(r_bf, r_pad_deck, com_to_feet_m, radar_m, pad.apron_radius_m)

        u_local = unit(r_bf)
        v_up = dot(v_bf, u_local)
        v_horiz_vec = sub(v_bf, scale(u_local, v_up))
        h_spd = norm(v_horiz_vec)
        spd = norm(v_bf)

        mass_now = max(1.0, float(v.mass))
        max_accel = float(v.available_thrust) / mass_now
        r_now_mag = norm(r_bf)
        g_mag = mu / max(1.0, r_now_mag * r_now_mag)
        drag_accel_bf = _read_drag_accel_bf(fl, mass_now)
        drag_eff_bf = scale(drag_accel_bf, _DRAG_CREDIT_FRAC)

        record_sample(ctx, "landing", srf_frame=body_frame)

        if sit in ("landed", "splashed"):
            v.control.throttle = 0.0
            ap.engaged = False
            v.control.sas = True
            set_flaps(v, forward=False, aft=False)
            diff = sub(r_bf, r_pad_deck)
            miss_m = norm(sub(diff, scale(u_pad, dot(diff, u_pad))))
            td_spd = float(getattr(fl, "speed", spd))
            play_jingle("touchdown")
            log.info(
                "Booster touchdown at %s (miss %.1f m, speed %.2f m/s, lat=%+.5f, lon=%+.5f).",
                pad.name,
                miss_m,
                td_spd,
                float(getattr(fl, "latitude", pad.lat)),
                float(getattr(fl, "longitude", pad.lon)),
            )
            record_sample(ctx, "surface", force=True, srf_frame=body_frame)
            record_event(ctx, "surface", f"Booster Touchdown ({miss_m:.1f} m)", srf_frame=body_frame)
            res = wait_until_settled(ctx, hold_sec=4.0)
            try:
                ctx.vessel.control.rcs = False
            except Exception:
                pass
            if isinstance(res, Ok):
                return Ok(detail=f"Landed {miss_m:.1f} m from {pad.name} ({td_spd:.2f} m/s)")
            return res

        if phase == "BRAKING":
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
            )
            cmd_dir = _clamp_angle_to_ref(cmd_dir, u_local, _BRAKING_MAX_TILT_DEG)
            t_go_prev = t_go
            ap.target_direction = cmd_dir

            if not legs_deployed and (foot_agl <= leg_deploy_alt_m or t_go <= 6.0):
                deploy_landing_legs(v, deployed=True)
                legs_deployed = True
                com_to_feet_m = measure_com_to_feet_m(v, legs_deployed=True)
                r_tgt_com = scale(u_pad, r_pad_mag + com_to_feet_m)
                r_aim_bf = add(r_tgt_com, scale(u_pad, AIM_ALT_M))
                log.info("Deployed landing legs at %.0f m foot AGL (t_go %.1f s, CoM-feet %.1f m).", foot_agl, t_go, com_to_feet_m)

            gated_thr, err_deg = alignment_gate(cur_dir, cmd_dir, raw_thr, max_err_deg=35.0)
            v.control.throttle = gated_thr

            dist_aim = norm(sub(r_bf, r_aim_bf))
            if (
                (foot_agl <= 26.0 and h_spd <= 1.2)
                or (t_go <= 1.2 and foot_agl <= 32.0 and h_spd <= 1.5)
                or (dist_aim <= 6.0 and h_spd <= 1.2)
                or foot_agl <= 12.0
            ):
                phase = "TERMINAL"
                if not legs_deployed:
                    deploy_landing_legs(v, deployed=True)
                    legs_deployed = True
                if not flaps_stowed:
                    set_flaps(v, forward=False, aft=False)
                    flaps_stowed = True
                try:
                    v.control.rcs = True
                except Exception:
                    pass
                com_to_feet_m = measure_com_to_feet_m(v, legs_deployed=True)
                log.info(
                    "Booster BRAKING -> TERMINAL (foot AGL %.1f m, Vspd %+.1f m/s, Hspd %.2f m/s).",
                    foot_agl,
                    v_up,
                    h_spd,
                )
                record_event(ctx, "landing", "Booster Terminal Flare", srf_frame=body_frame)
                continue
            diag_extra = f"t_go={t_go:.1f}s dist={dist_aim:.0f}m"
        else:
            term_tilt_deg = compute_booster_terminal_tilt_deg(foot_agl)
            cmd_dir, raw_thr = compute_terminal_command(
                foot_agl,
                v_up,
                v_horiz_vec,
                u_local,
                g_mag,
                max_accel,
                touchdown_speed,
                horiz_gain=_TERMINAL_HORIZ_GAIN,
                max_tilt_deg=term_tilt_deg,
            )
            ap.target_direction = cmd_dir
            gated_thr, err_deg = alignment_gate(cur_dir, cmd_dir, raw_thr, max_err_deg=45.0)
            v.control.throttle = gated_thr
            diag_extra = f"foot_agl={foot_agl:.1f}m tilt_cap={term_tilt_deg:.1f}deg"

        if v.control.throttle > 0.05 and float(v.thrust) < 0.1:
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
                v.control.throttle * 100.0,
                err_deg,
                diag_extra,
            )
            last_debug = now

        time.sleep(_LOOP_DT_S)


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
    leg_deploy_alt_m: float = 250.0,
    wait_comms: bool = True,
) -> Outcome:
    """Fly an autonomous Grasshopper suborbital hop from KSC Pad to `pad` using `fsw/pdg.py`.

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

    # Configure clean ascent hardware BEFORE lighting engines.
    set_flaps(v, forward=False, aft=False)
    selected_asc = select_landing_engines(v, count=ascent_engines)
    if not selected_asc:
        return Failed(reason="No engines found on booster for hop ascent.")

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
        if est_land_twr < 1.05:
            return Failed(
                reason=(
                    f"Estimated landing SL TWR {est_land_twr:.2f} with {landing_engines} engine(s) too low "
                    f"(pad mass {mass_kg / 1000.0:.1f} t; drain fuel or raise landing_engines)."
                )
            )

    com_to_feet_m = measure_com_to_feet_m(v)
    r_tgt_com = scale(u_pad, r_pad_mag + com_to_feet_m)
    r_aim_bf = add(r_tgt_com, scale(u_pad, AIM_ALT_M))
    v_aim_bf = scale(u_pad, -AIM_DESCENT_MS)
    climb_clear_m = min(70.0, max(35.0, 0.02 * float(apex_alt_m)))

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

    try:
        ctx.mj.ascent_guidance.enabled = False
        ctx.mj.landing_guidance.abort_autoland()
    except Exception:
        pass
    clear_nodes(ctx)
    set_smart_ass(ctx, "off")
    warp.stop(ctx)

    tr = None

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

    record_sample(ctx, "ascent", force=True, srf_frame=body_frame)
    record_event(ctx, "ascent", f"Booster Hop Liftoff ({target_pad.name})", srf_frame=body_frame)

    try:
        v.control.sas = False
        v.control.rcs = False
        v.control.throttle = 0.0
        ap = v.auto_pilot
        ap.reference_frame = body_frame
        ap.target_roll = float("nan")
        ap.target_direction = u_start_up
        ap.engaged = True

        # Spool selected engines and verify live thrust before releasing clamps directly (never stage unselected engines).
        clamps = list(getattr(getattr(v, "parts", None), "launch_clamps", ()) or ())
        if clamps:
            v.control.throttle = 0.85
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
                v.control.throttle = 0.0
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

        while True:
            v = ctx.vessel
            sit = v.situation.name
            fl = v.flight(body_frame)
            r_bf: Vec3 = tuple(float(x) for x in v.position(body_frame))  # type: ignore[assignment]
            v_bf: Vec3 = tuple(float(x) for x in v.velocity(body_frame))  # type: ignore[assignment]
            cur_dir: Vec3 = tuple(float(x) for x in v.direction(body_frame))  # type: ignore[assignment]

            u_local = unit(r_bf)
            v_up = dot(v_bf, u_local)
            v_horiz_vec = sub(v_bf, scale(u_local, v_up))
            h_spd = norm(v_horiz_vec)
            spd = norm(v_bf)

            mass_now = max(1.0, float(v.mass))
            max_accel = float(v.available_thrust) / mass_now
            alt_m = max(0.0, norm(r_bf) - radius_m)
            drag_accel_bf = _read_drag_accel_bf(fl, mass_now)
            drag_k = _update_drag_k(drag_k, drag_accel_bf, spd, alt_m)

            radar_raw = getattr(fl, "surface_altitude", None)
            radar_m = float(radar_raw) if isinstance(radar_raw, (int, float)) and not isinstance(radar_raw, bool) else None
            foot_agl = compute_effective_foot_agl(r_bf, r_pad_deck, com_to_feet_m, radar_m, target_pad.apron_radius_m)
            now = time.monotonic()

            record_sample(ctx, "ascent" if phase in ("CLIMB", "BOOST") else "coast", srf_frame=body_frame)

            if phase == "COAST" and sit in ("landed", "splashed"):
                v.control.throttle = 0.0
                return Failed(reason=f"Unexpected ground contact during booster COAST ({target_pad.name}).")

            err_deg = 0.0
            diag_extra = ""

            if phase == "CLIMB":
                ap.target_direction = u_start_up
                gated_thr, err_deg = alignment_gate(cur_dir, u_start_up, 1.0, max_err_deg=30.0)
                v.control.throttle = gated_thr

                if not legs_retracted and foot_agl > 20.0:
                    deploy_landing_legs(v, deployed=False)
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
                )
                ap.target_direction = cmd_dir
                if raw_thr <= 0.0:
                    v.control.throttle = 0.0
                    v.control.rcs = True
                    active_land = select_landing_engines(v, count=landing_engines)
                    total_engs = len(list(getattr(v.parts, "engines", ()) or ()))
                    sl_land_twr = _landing_available_thrust(v, body) / max(1.0, mass_now * g_local)
                    if sl_land_twr < 1.20 and len(active_land) < total_engs:
                        bumped = min(total_engs, len(active_land) + 1)
                        log.warning(
                            "Post-MECO landing SL TWR %.2f with %d engine(s) < 1.20 — stepping up to %d engine(s).",
                            sl_land_twr,
                            len(active_land),
                            bumped,
                        )
                        active_land = select_landing_engines(v, count=bumped)
                    com_to_feet_m = measure_com_to_feet_m(v, legs_deployed=False)
                    r_tgt_com = scale(u_pad, r_pad_mag + com_to_feet_m)
                    r_aim_bf = add(r_tgt_com, scale(u_pad, AIM_ALT_M))
                    tr = _configure_booster_trajectories(
                        ctx, body, target_pad, r_pad_deck, body_frame, entry_mode="tail_first"
                    )
                    last_traj_poll = -999.0
                    cached_coast_imp = None
                    phase = "COAST"
                    log.info(
                        "Booster BOOST -> COAST (MECO, Alt %.0f m, Vspd %+.1f m/s, Hspd %.1f m/s, %d landing engines).",
                        foot_agl,
                        v_up,
                        h_spd,
                        len(active_land),
                    )
                    record_sample(ctx, "coast", force=True, srf_frame=body_frame)
                    record_event(ctx, "coast", "Booster Hop MECO", srf_frame=body_frame)
                    continue
                gated_thr, err_deg = alignment_gate(cur_dir, cmd_dir, raw_thr, max_err_deg=_BOOST_MAX_ERR_DEG)
                if err_deg <= _BOOST_MAX_ERR_DEG:
                    gated_thr = max(_BOOST_MIN_GIMBAL_THROTTLE, gated_thr)
                v.control.throttle = gated_thr
                diag_extra = f"dv_rem={dv_rem:.1f}m/s"

            elif phase == "COAST":
                v.control.throttle = 0.0
                if use_flaps and not flaps_deployed and v_up <= 15.0:
                    set_flaps(v, forward=True, aft=False)
                    flaps_deployed = True

                # Flaps stow immediately on BRAKING ignition, so only credit clean-hull drag while flaps are open.
                drag_frac = _DRAG_CREDIT_OPEN_FLAPS_FRAC if flaps_deployed else _DRAG_CREDIT_FRAC
                drag_eff_bf = scale(drag_accel_bf, drag_frac)
                max_accel_sl = _landing_available_thrust(v, body) / mass_now
                ignite, pdg_dir, thr_prev, t_go_opt, _ = should_start_braking(
                    r_bf,
                    v_bf,
                    r_aim_bf,
                    v_aim_bf,
                    mu,
                    omega_vec,
                    max_accel_sl,
                    drag_accel_bf=drag_eff_bf,
                )
                if v_up < -1.0 and ignite:
                    log.info(
                        "Booster COAST -> BRAKING (FootAGL %.0f m, Vspd %+.1f m/s, Hspd %.1f m/s, t_go %.1f s).",
                        foot_agl,
                        v_up,
                        h_spd,
                        t_go_opt,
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
                    )

                _, _, trig_frac = adaptive_pdg_limits(max_accel_sl, g_local)
                prealign_thresh = max(0.55, trig_frac - 0.12)
                if v_up > 15.0:
                    # Climbing post-MECO with stowed flaps: fly zero-AoA surface prograde up to apex.
                    cmd_dir = unit(v_bf, fallback=u_local)
                elif v_up < -5.0 and thr_prev < prealign_thresh:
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

            if v.control.throttle > 0.05 and float(v.thrust) < 0.1:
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
                    v.control.throttle * 100.0,
                    err_deg,
                    diag_extra,
                )
                last_debug = now

            time.sleep(_LOOP_DT_S)
    except KeyboardInterrupt:
        log.warning("KeyboardInterrupt — disarming booster hop controller.")
        raise
    finally:
        _disarm_booster(ctx, tr, body_frame)


def land_booster_at_pad(
    ctx: FlightContext,
    pad: LandingPad | str,
    *,
    landing_engines: int = 2,
    entry_mode: str = "tail_first",
    touchdown_speed: float = 1.5,
    leg_deploy_alt_m: float = 250.0,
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
    selected_land = select_landing_engines(v, count=landing_engines)
    if not selected_land:
        return Failed(reason="No engines found on booster for propulsive landing.")
    if float(v.available_thrust) <= 0.0:
        return Failed(reason="No active thrust available on selected landing engines.")

    deploy_landing_legs(v, deployed=False)
    set_flaps(v, forward=False, aft=False)

    com_to_feet_m = measure_com_to_feet_m(v, legs_deployed=False)
    r_tgt_com = scale(u_pad, r_pad_mag + com_to_feet_m)
    r_aim_bf = add(r_tgt_com, scale(u_pad, AIM_ALT_M))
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

    in_blackout_sas = False
    flaps_state: tuple[bool, bool] = (False, False)
    drag_k = _DEFAULT_DRAG_K
    last_info = 0.0
    last_debug = 0.0
    last_traj_poll = -999.0
    cached_entry_dir: Vec3 | None = None

    record_sample(ctx, "reentry", force=True, srf_frame=body_frame)
    record_event(ctx, "reentry", f"Booster Entry ({target_pad.name}, {mode})", srf_frame=body_frame)

    try:
        v.control.sas = False
        v.control.rcs = False
        v.control.throttle = 0.0
        ap = v.auto_pilot
        ap.reference_frame = body_frame
        ap.target_roll = float("nan")
        ap.engaged = True

        while True:
            v = ctx.vessel
            sit = v.situation.name
            fl = v.flight(body_frame)
            r_bf: Vec3 = tuple(float(x) for x in v.position(body_frame))  # type: ignore[assignment]
            v_bf: Vec3 = tuple(float(x) for x in v.velocity(body_frame))  # type: ignore[assignment]
            cur_dir: Vec3 = tuple(float(x) for x in v.direction(body_frame))  # type: ignore[assignment]

            if sit in ("landed", "splashed"):
                v.control.throttle = 0.0
                return Failed(reason=f"Unexpected ground contact during atmospheric descent ({sit}).")

            u_local = unit(r_bf)
            v_up = dot(v_bf, u_local)
            h_spd = norm(sub(v_bf, scale(u_local, v_up)))
            spd = norm(v_bf)
            alt_m = max(0.0, norm(r_bf) - radius_m)
            alt_km = alt_m / 1000.0
            mass_now = max(1.0, float(v.mass))
            max_accel = float(v.available_thrust) / mass_now
            drag_accel_bf = _read_drag_accel_bf(fl, mass_now)
            drag_k = _update_drag_k(drag_k, drag_accel_bf, spd, alt_m)
            peak_skin_k = _peak_skin_temp_k(v)

            radar_raw = getattr(fl, "surface_altitude", None)
            radar_m = float(radar_raw) if isinstance(radar_raw, (int, float)) and not isinstance(radar_raw, bool) else None
            foot_agl = compute_effective_foot_agl(r_bf, r_pad_deck, com_to_feet_m, radar_m, target_pad.apron_radius_m)
            now = time.monotonic()

            record_sample(ctx, "reentry" if alt_km > 15.0 else "landing", srf_frame=body_frame)

            # Uncrewed plasma blackout guard -> hand off attitude hold to stock SAS retrograde.
            has_link = _has_control_link(v)
            if v.crew_count == 0 and not in_blackout_sas and not has_link and 25.0 <= alt_km <= 56.0 and spd > 1300.0:
                ap.engaged = False
                v.control.sas = True
                try:
                    v.control.sas_mode = ctx.sc.SASMode.retrograde
                except Exception:
                    pass
                in_blackout_sas = True
                log.info("Plasma blackout (Alt %.1f km, %.0f m/s) — holding stock SAS retrograde.", alt_km, spd)
                record_event(ctx, "reentry", "Booster Blackout SAS", srf_frame=body_frame)
            elif in_blackout_sas and (has_link or alt_km < 25.0 or spd < 1200.0):
                v.control.sas = False
                ap.reference_frame = body_frame
                ap.target_roll = float("nan")
                ap.engaged = True
                in_blackout_sas = False
                log.info("Plasma blackout cleared (Alt %.1f km, %.0f m/s) — resuming autopilot.", alt_km, spd)

            # Flap configuration: tail-first uses AF-50F as top-mounted aero stabilizers; belly-flop adds AF-50A high.
            if not in_blackout_sas:
                if alt_km <= 50.0 and peak_skin_k < _MAX_ENTRY_FLAP_SKIN_K:
                    if mode == "belly_flop" and foot_agl > 2000.0:
                        want_flaps = (True, True)
                    else:
                        want_flaps = (True, False)
                else:
                    want_flaps = (False, False)
                if want_flaps != flaps_state:
                    set_flaps(v, forward=want_flaps[0], aft=want_flaps[1])
                    flaps_state = want_flaps

            # Evaluate PDG suicide-burn ignition once in the lower atmosphere and descending.
            thr_prev = 0.0
            t_go_opt = 0.0
            prealign_thresh = 0.73
            pdg_dir = unit(scale(v_bf, -1.0), fallback=u_local)
            if not in_blackout_sas and foot_agl <= 15_000.0 and v_up < -1.0:
                drag_frac = _DRAG_CREDIT_OPEN_FLAPS_FRAC if any(flaps_state) else _DRAG_CREDIT_FRAC
                drag_eff_bf = scale(drag_accel_bf, drag_frac)
                max_accel_sl = _landing_available_thrust(v, body) / mass_now
                g_now = mu / max(1.0, norm(r_bf) * norm(r_bf))
                _, _, trig_frac = adaptive_pdg_limits(max_accel_sl, g_now)
                prealign_thresh = max(0.55, trig_frac - 0.12)
                ignite, pdg_dir, thr_prev, t_go_opt, _ = should_start_braking(
                    r_bf,
                    v_bf,
                    r_aim_bf,
                    v_aim_bf,
                    mu,
                    omega_vec,
                    max_accel_sl,
                    drag_accel_bf=drag_eff_bf,
                )
                if ignite:
                    if mode == "belly_flop" and flaps_state[1]:
                        set_flaps(v, forward=True, aft=False)
                        flaps_state = (True, False)
                    log.info(
                        "Booster ENTRY -> BRAKING (FootAGL %.0f m, Vspd %+.1f m/s, Hspd %.1f m/s, t_go %.1f s).",
                        foot_agl,
                        v_up,
                        h_spd,
                        t_go_opt,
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
                    )

            err_deg = 0.0
            if not in_blackout_sas:
                if thr_prev >= prealign_thresh and foot_agl <= 15_000.0:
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
        _disarm_booster(ctx, tr, body_frame)
