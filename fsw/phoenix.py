"""Gen-3 belly-first reusable booster recovery & pad hop controller over `fsw/pdg.py`."""

from __future__ import annotations

from dataclasses import dataclass, field
import itertools
import math
import time

import krpc

from .bodies import KSC_LANDING_ZONES, LandingPad
from .connection import FlightContext
from .landing import wait_until_settled
from .log import get_logger, play_jingle
from .maneuver import clear_nodes, set_smart_ass
from .outcomes import BurnedOut, Failed, Ok, Outcome, Tipped
from .pdg import (
    AIM_ALT_M, AIM_DESCENT_MS, Vec3, add, alignment_gate, compute_pdg_command, cross,
    dot, effective_gravity_bf, great_circle_distance_m, norm, scale, should_start_braking, sub, unit,
)
from .recorder import record_event, record_sample
from .reentry import _are_legs_deployed, deorbit_to_ksc, deploy_landing_legs
from . import warp

log = get_logger("phoenix")

PHOENIX_DESCENT_ANGLES: tuple[float, float, float, float] = (80.0, 80.0, 75.0, 180.0)
_LOOP_DT_S, _TRAJ_POLL_S, _SCALE_H_M, _NOZZLE_OFFSET_M = 0.05, 0.30, 5600.0, 1.50
_PREFLIP_ALT_M, _FLIP_LEAD_S, _FLIP_MIN_THR, _FLIP_STOW_AOA_DEG = 4000.0, 3.5, 0.35, 35.0
_GLIDE_BASE_AOA, _GLIDE_MIN_AOA, _GLIDE_MAX_AOA, _GLIDE_MAX_BANK = 78.0, 60.0, 88.0, 15.0
_FLAP_BASE_FRAC, _FLAP_BASE_DEG, _FLAP_MAX_DEG, _DEFAULT_CS_MAX_DEG, _AIRBRAKE_MAX_SKIN_K = 0.45, 30.0, 65.0, 25.0, 1100.0
_TD_ENTRY_M, _TD_VERT_M, _TD_MAX_TILT, _TD_H_GAIN, _TD_V_GAIN = 25.0, 12.0, 8.0, 0.6, 0.14
_LEG_ALT_M, _LEG_T_GO_S, _BELLY_HOP_M, _BOOST_MAX_AOA = 250.0, 8.0, 5000.0, 5.0


def _num(val) -> float | None:
    return float(val) if not isinstance(val, bool) and isinstance(val, (int, float)) and math.isfinite(float(val)) else None


def _safe_set(obj, attr: str, val) -> None:
    try:
        setattr(obj, attr, val)
    except Exception:
        pass


def resolve_landing_pad(pad: LandingPad | str) -> LandingPad:
    """Resolve a `LandingPad` instance or `KSC_LANDING_ZONES` key/name (`lz_1`, `lz_2`, `lz_3`)."""
    if isinstance(pad, LandingPad):
        return pad
    raw = str(pad).strip().lower()
    key = raw.replace("-", "_").replace(" ", "_")
    if key in KSC_LANDING_ZONES:
        return KSC_LANDING_ZONES[key]
    for k, zone in KSC_LANDING_ZONES.items():
        if raw in zone.name.lower() or key == k or key.endswith(f"_{k}"):
            return zone
    raise ValueError(f"Unknown landing pad '{pad}'. Known KSC pads: {', '.join(sorted(KSC_LANDING_ZONES))}.")


def measure_com_to_feet_m(vessel, *, leg_drop_below_nozzles_m: float = 0.78, legs_deployed: bool | None = None) -> float:
    """Measure CoM height (m) above deployed leg footpads excluding `launchClamp1`, engines, and `ModuleWaterfallFX`."""
    ref = getattr(vessel, "reference_frame", None)
    deployed = _are_legs_deployed(vessel) if legs_deployed is None else bool(legs_deployed)
    parts_obj = getattr(vessel, "parts", None)
    clamp_parts = [getattr(c, "part", c) for c in (getattr(parts_obj, "launch_clamps", ()) or ())]
    eng_parts = [getattr(e, "part", e) for e in (getattr(parts_obj, "engines", ()) or ())]
    non_fx_mins: list[float] = []
    nozzle_mins: list[float] = []

    for part in getattr(parts_obj, "all", ()) or ():
        if str(getattr(part, "name", "") or "") == "launchClamp1" or any(part == cp for cp in clamp_parts):
            continue
        is_eng = getattr(part, "engine", None) is not None or any(part == ep for ep in eng_parts)
        has_wf = any("waterfall" in str(getattr(m, "name", "") or "").lower() for m in (getattr(part, "modules", ()) or ()))
        if is_eng or has_wf:
            if is_eng:
                try:
                    if (py := _num(part.position(ref)[1])) is not None:
                        nozzle_mins.append(py - _NOZZLE_OFFSET_M)
                except Exception:
                    pass
            continue
        try:
            bbox = part.bounding_box(ref)
            min_pt = getattr(bbox, "min", None) or (bbox[0] if isinstance(bbox, (list, tuple)) and bbox else None)
            if min_pt is not None and len(min_pt) >= 2 and (py := _num(min_pt[1])) is not None:
                non_fx_mins.append(py)
        except Exception:
            continue

    for ep in ([] if nozzle_mins else eng_parts):
        try:
            if (py := _num(ep.position(ref)[1])) is not None:
                nozzle_mins.append(py - _NOZZLE_OFFSET_M)
        except Exception:
            continue

    non_fx_y = min(non_fx_mins) if non_fx_mins else None
    eng_y = min(nozzle_mins) if nozzle_mins else None
    est: float | None = None
    if deployed:
        if non_fx_y is not None and (eng_y is None or non_fx_y <= eng_y):
            est = max(0.0, -non_fx_y)
        elif eng_y is not None:
            est = max(0.0, -eng_y) + float(leg_drop_below_nozzles_m)
    elif floors := [y for y in (non_fx_y, eng_y) if y is not None]:
        est = max(0.0, -min(floors)) + float(leg_drop_below_nozzles_m)

    sit = str(getattr(getattr(vessel, "situation", None), "name", "") or "")
    if sit in ("pre_launch", "landed"):
        try:
            bref = getattr(getattr(getattr(vessel, "orbit", None), "body", None), "reference_frame", None)
            srf = _num(getattr(vessel.flight(bref) if bref is not None else vessel.flight(), "surface_altitude", None))
            if srf is not None and 2.0 <= srf <= 45.0:
                if est is None or (sit == "landed" and abs(est - srf) > 6.0) or (sit == "pre_launch" and est > srf + 8.0):
                    est = srf
        except Exception:
            pass
    return float(est) if est is not None else 0.0


def _engine_sl_thrust_n(eng) -> float:
    if callable(fn := getattr(eng, "max_thrust_at", None)):
        try:
            if (val := _num(fn(1.0))) is not None and val > 0.0:
                return val
        except Exception:
            pass
    vac, isp_sl, isp_vac = _num(getattr(eng, "max_vacuum_thrust", None)), _num(getattr(eng, "kerbin_sea_level_specific_impulse", None)), _num(getattr(eng, "vacuum_specific_impulse", None))
    if vac and vac > 0.0 and isp_sl and isp_sl > 0.0 and isp_vac and isp_vac > 0.0:
        return vac * (isp_sl / isp_vac)
    for attr in ("thrust_sl", "max_thrust", "max_vacuum_thrust", "available_thrust"):
        if (val := _num(getattr(eng, attr, None))) is not None and val > 0.0:
            return val
    return 1.0


def _choose_symmetric_indices(positions_xz: list[tuple[float, float]], weights: list[float], k: int) -> list[int]:
    n = len(positions_xz)
    k = max(1, min(int(k), n))
    if k == n:
        return list(range(n))
    w_tot = sum(weights)
    cx, cz = sum(w * p[0] for p, w in zip(positions_xz, weights)) / w_tot, sum(w * p[1] for p, w in zip(positions_xz, weights)) / w_tot
    centered = [(p[0] - cx, p[1] - cz) for p in positions_xz]
    radii = [math.hypot(dx, dz) for dx, dz in centered]
    is_ctr = [r <= max(0.20, 0.20 * max(radii, default=0.0)) for r in radii]
    if k == 1:
        return [min(range(n), key=lambda i: (round(radii[i], 4), i))]
    want_ctr = (k % 2 == 1) and any(is_ctr)
    if n > 18:
        chosen: list[int] = []
        rem = set(range(n))
        if want_ctr:
            ctr = min(rem, key=lambda i: (round(radii[i], 4), i))
            chosen.append(ctr)
            rem.remove(ctr)
        while len(chosen) + 2 <= k and len(rem) >= 2:
            mx0 = sum(weights[i] * centered[i][0] for i in chosen)
            mz0 = sum(weights[i] * centered[i][1] for i in chosen)
            w0 = sum(weights[i] for i in chosen)
            outers_now = [i for i in chosen if not is_ctr[i]]

            def _pair_score(ab: tuple[int, int]) -> tuple:
                a, b = ab
                wt = w0 + weights[a] + weights[b]
                mom = math.hypot(mx0 + weights[a] * centered[a][0] + weights[b] * centered[b][0], mz0 + weights[a] * centered[a][1] + weights[b] * centered[b][1]) / wt
                span = math.hypot(centered[a][0] - centered[b][0], centered[a][1] - centered[b][1])
                sep = min((math.hypot(centered[x][0] - centered[o][0], centered[x][1] - centered[o][1]) for x in (a, b) for o in outers_now), default=radii[a] + radii[b])
                ring_pref = -round(sep, 3) if outers_now else round(radii[a] + radii[b], 3)
                return (round(mom, 4), round(abs(radii[a] - radii[b]), 3), ring_pref, -round(span, 3), ab)

            a_best, b_best = min(itertools.combinations(sorted(rem), 2), key=_pair_score)
            chosen.extend((a_best, b_best))
            rem.discard(a_best)
            rem.discard(b_best)
        while len(chosen) < k and rem:
            mx0 = sum(weights[i] * centered[i][0] for i in chosen)
            mz0 = sum(weights[i] * centered[i][1] for i in chosen)
            w0 = sum(weights[i] for i in chosen)
            nxt = min(sorted(rem), key=lambda i: (round(math.hypot(mx0 + weights[i] * centered[i][0], mz0 + weights[i] * centered[i][1]) / (w0 + weights[i]), 4), round(radii[i], 4), i))
            chosen.append(nxt)
            rem.remove(nxt)
        return sorted(chosen)

    def _score(comb: tuple[int, ...]) -> tuple:
        cw = sum(weights[i] for i in comb)
        mom = math.hypot(sum(weights[i] * centered[i][0] for i in comb) / cw, sum(weights[i] * centered[i][1] for i in comb) / cw)
        outers = [i for i in comb if not is_ctr[i]]
        pair_d = min((math.hypot(centered[a][0] - centered[b][0], centered[a][1] - centered[b][1]) for a, b in itertools.combinations(outers, 2)), default=0.0)
        return (round(mom, 4), 0 if (any(is_ctr[i] for i in comb) == want_ctr) else 1, -round(pair_d, 4), comb)

    return list(min(itertools.combinations(range(n), k), key=_score))


def configure_landing_engines(
    engines, count: int | None, dry_mass_t: float, g_m_s2: float, *, target_twr: float = 2.5, ref_frame=None
) -> list:
    """Keep center or symmetric opposite engines active, shut down outer engines, set `gimbal_limit=1.0` and `thrust_limit`."""
    eng_list = list(engines or ())
    if not eng_list:
        return []
    positions_xz: list[tuple[float, float]] = []
    sl_thrusts = [max(1.0, _engine_sl_thrust_n(e)) for e in eng_list]
    for eng in eng_list:
        part = getattr(eng, "part", None)
        rf = ref_frame if ref_frame is not None else getattr(getattr(part, "vessel", None), "reference_frame", None)
        try:
            pos = part.position(rf) if part is not None else (0.0, 0.0, 0.0)
            positions_xz.append((float(pos[0]), float(pos[2])))
        except Exception:
            positions_xz.append((0.0, 0.0))

    weight_n = max(1.0, float(dry_mass_t) * 1000.0 * float(g_m_s2))
    if count is None:
        w_tot = sum(sl_thrusts)
        cx, cz = sum(w * p[0] for p, w in zip(positions_xz, sl_thrusts)) / w_tot, sum(w * p[1] for p, w in zip(positions_xz, sl_thrusts)) / w_tot
        radii = [math.hypot(p[0] - cx, p[1] - cz) for p in positions_xz]
        any_ctr = any(r <= max(0.20, 0.20 * max(radii, default=0.0)) for r in radii)
        cands = list(dict.fromkeys([*(c for c in ([1, 3, 5, 7, 9] if any_ctr else [2, 4, 6, 8]) if c <= len(eng_list)), *range(1, len(eng_list) + 1)]))
        chosen = _choose_symmetric_indices(positions_xz, sl_thrusts, cands[-1])
        for cand in cands:
            idxs = _choose_symmetric_indices(positions_xz, sl_thrusts, cand)
            if sum(sl_thrusts[i] for i in idxs) >= min(float(target_twr), 1.8) * weight_n:
                chosen = idxs
                break
    else:
        chosen = _choose_symmetric_indices(positions_xz, sl_thrusts, count)

    chosen_set = set(chosen)
    thrust_lim = max(0.15, min(1.0, (float(target_twr) * weight_n) / max(1.0, sum(sl_thrusts[i] for i in chosen_set))))
    selected = []
    for idx, eng in enumerate(eng_list):
        want = idx in chosen_set
        if bool(getattr(eng, "active", False)) != want:
            _safe_set(eng, "active", want)
        if want:
            selected.append(eng)
            if hasattr(eng, "gimbal_limit") and getattr(eng, "gimballed", True):
                _safe_set(eng, "gimbal_limit", 1.0)
            _safe_set(eng, "thrust_limit", thrust_lim)
    return selected


def compute_starship_flap_fractions(
    pitch_cmd: float, roll_cmd: float, *, base_fraction: float = _FLAP_BASE_FRAC
) -> tuple[float, float, float, float]:
    """Return normalized `[0.0 .. 1.0]` leeward fold fractions `(fwd_L, fwd_R, aft_L, aft_R)` (`0.45` neutral V, `0.0` flat windward, `1.0` full leeward tuck)."""
    b, p, r = float(base_fraction), float(pitch_cmd), float(roll_cmd)
    return (
        max(0.0, min(1.0, b * (1.0 - p - r))),
        max(0.0, min(1.0, b * (1.0 - p + r))),
        max(0.0, min(1.0, b * (1.0 + p - r))),
        max(0.0, min(1.0, b * (1.0 + p + r))),
    )


def compute_starship_flap_angles(
    pitch_cmd: float, roll_cmd: float, *, base_dihedral_deg: float = _FLAP_BASE_DEG, max_angle_deg: float = _FLAP_MAX_DEG
) -> tuple[float, float, float, float]:
    """Return `(fwd_L, fwd_R, aft_L, aft_R)` leeward fold angles (deg) for longitudinal Starship flank flaps."""
    base, hi, p, r = float(base_dihedral_deg), max(0.0, float(max_angle_deg)), float(pitch_cmd), float(roll_cmd)
    return (
        max(0.0, min(hi, base * (1.0 - p - r))),
        max(0.0, min(hi, base * (1.0 - p + r))),
        max(0.0, min(hi, base * (1.0 + p - r))),
        max(0.0, min(hi, base * (1.0 + p + r))),
    )


@dataclass(frozen=True)
class _FlapHandle:
    cs: object
    max_angle_deg: float = _DEFAULT_CS_MAX_DEG
    min_angle_deg: float = -_DEFAULT_CS_MAX_DEG
    leeward_sign: float = 1.0
    unidirectional: bool = False
    zp_z: float = 1.0
    z_mid: float | None = None
    explicit_mirror: bool | None = None
    uses_mirror_deploy: bool = False


def _parse_bool_flag(val) -> bool | None:
    if isinstance(val, bool):
        return val
    s = str(val or "").strip().lower()
    if s in ("true", "1", "yes"):
        return True
    if s in ("false", "0", "no"):
        return False
    return None


def _read_mirror_deploy(cs, part) -> bool | None:
    for obj in (cs, part):
        if obj is None:
            continue
        for attr in ("mirror_deploy", "mirrorDeploy"):
            if (b := _parse_bool_flag(getattr(obj, attr, None))) is not None:
                return b
    for attr in ("sym_method", "symmetry_method", "symmetry_mode"):
        raw = getattr(part, attr, None) if part is not None else None
        s = str(getattr(raw, "name", raw) or "").strip().lower()
        if "mirror" in s:
            return True
        if "radial" in s:
            return False
    for mod in getattr(part, "modules", ()) or ():
        mname = str(getattr(mod, "name", "") or "")
        if "controlsurface" not in mname.lower() and "aerosurface" not in mname.lower() and "flap" not in mname.lower():
            continue
        for attr in ("mirror_deploy", "mirrorDeploy"):
            if (b := _parse_bool_flag(getattr(mod, attr, None))) is not None:
                return b
        for fld in getattr(mod, "field_list", ()) or ():
            fn = str(getattr(fld, "name", "") or "").lower().replace("_", "")
            fg = str(getattr(fld, "gui_name", "") or "").lower().replace("_", "").replace(" ", "")
            if fn == "mirrordeploy" or fg == "mirrordeploy":
                if isinstance(getattr(fld, "bool_value", None), bool):
                    return bool(fld.bool_value)
                if (b := _parse_bool_flag(getattr(fld, "value", None))) is not None:
                    return b
        fmap = getattr(mod, "fields", None)
        if isinstance(fmap, dict):
            for k, v in fmap.items():
                if str(k).lower().replace("_", "").replace(" ", "") == "mirrordeploy":
                    if (b := _parse_bool_flag(v)) is not None:
                        return b
        # Never parse mirrorDeploy from mod.config: kRPC returns the prefab .cfg (mirrorDeploy=false),
        # not live per-instance VAB mirror state.
    return None


def _uses_mirror_deploy(part) -> bool:
    if part is None:
        return False
    if str(getattr(part, "name", "") or "").lower().startswith("oops-pf-"):
        return True
    for mod in getattr(part, "modules", ()) or ():
        mname = str(getattr(mod, "name", "") or "").lower()
        if "controlsurface" not in mname and "aerosurface" not in mname and "flap" not in mname:
            continue
        for attr in ("uses_mirror_deploy", "usesMirrorDeploy"):
            if _parse_bool_flag(getattr(mod, attr, None)) is True:
                return True
        cfg = str(getattr(mod, "config", "") or "")
        for line in cfg.splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                if k.strip().lower().replace("_", "") == "usesmirrordeploy" and _parse_bool_flag(v) is True:
                    return True
    return False


def _part_bbox_z_mid(part, vessel_ref) -> float | None:
    bbox_fn = getattr(part, "bounding_box", None)
    if not callable(bbox_fn):
        return None
    try:
        bbox = bbox_fn(vessel_ref)
        min_pt = getattr(bbox, "min", None) or (bbox[0] if isinstance(bbox, (list, tuple)) and len(bbox) >= 2 else None)
        max_pt = getattr(bbox, "max", None) or (bbox[1] if isinstance(bbox, (list, tuple)) and len(bbox) >= 2 else None)
        if min_pt is not None and max_pt is not None and len(min_pt) >= 3 and len(max_pt) >= 3:
            z0, z1 = _num(min_pt[2]), _num(max_pt[2])
            if z0 is not None and z1 is not None:
                return 0.5 * (z0 + z1)
    except Exception:
        pass
    return None


def _resolve_flap_handle(cs, part, vessel_ref) -> _FlapHandle:
    raw_max = _num(getattr(cs, "max_deploy_angle", None))
    max_deg = abs(raw_max) if (raw_max is not None and abs(raw_max) > 0.5) else _DEFAULT_CS_MAX_DEG
    raw_min = _num(getattr(cs, "min_deploy_angle", None))
    min_deg = raw_min if raw_min is not None else -max_deg
    if min_deg >= -0.5:
        return _FlapHandle(cs=cs, max_angle_deg=max_deg, min_angle_deg=min_deg, leeward_sign=1.0, unidirectional=True)
    inv_sign = -1.0 if bool(getattr(cs, "inverted", False)) else 1.0
    explicit_mirror = _read_mirror_deploy(cs, part)
    mirror_sign = -1.0 if explicit_mirror is True else 1.0
    zp_z = 1.0
    rot_fn = getattr(part, "rotation", None)
    if callable(rot_fn):
        try:
            q = rot_fn(vessel_ref)
            if isinstance(q, (list, tuple)) and len(q) == 4 and all(_num(v) is not None for v in q):
                qx, qy, qz, qw = float(q[0]), float(q[1]), float(q[2]), float(q[3])
                cand_z = 1.0 - 2.0 * (qx * qx + qy * qy)
                if abs(cand_z) > 0.15:
                    zp_z = cand_z
                else:
                    yp_z = 2.0 * (qy * qz + qw * qx)
                    if abs(yp_z) > 0.15:
                        zp_z = yp_z
        except Exception:
            pass
    sign = 1.0 if (inv_sign * mirror_sign * zp_z) >= 0.0 else -1.0
    return _FlapHandle(
        cs=cs,
        max_angle_deg=max_deg,
        min_angle_deg=min_deg,
        leeward_sign=sign,
        unidirectional=False,
        zp_z=zp_z,
        z_mid=_part_bbox_z_mid(part, vessel_ref),
        explicit_mirror=explicit_mirror,
        uses_mirror_deploy=_uses_mirror_deploy(part),
    )


@dataclass
class PhoenixHardware:
    """Cached vessel handles so flip, braking, and touchdown never rescan the craft."""

    engines: list = field(default_factory=list)
    saved_engines: list[tuple[object, bool, float, float | None]] = field(default_factory=list)
    airbrakes: list = field(default_factory=list)
    flank_flaps: tuple[list[_FlapHandle], list[_FlapHandle], list[_FlapHandle], list[_FlapHandle]] = field(default_factory=lambda: ([], [], [], []))
    saved_surfaces: list[tuple[object, float, bool, bool, bool, bool, float]] = field(default_factory=list)
    flap_state: dict[int, tuple[bool, float]] = field(default_factory=dict)
    flap_axes_locked: bool = False
    anchor_part: object | None = None
    thermal_parts: list = field(default_factory=list)
    part_count: int = 0
    com_to_feet_ref_m: float = 0.0
    anchor_to_feet_m: float | None = None
    sl_landing_thrust_n: float = 0.0
    airbrakes_deployed: bool | None = None


def scan_phoenix_hardware(vessel) -> PhoenixHardware:
    """Scan `vessel` once pre-flight and cache engine, airbrake, flank-flap, CoM-anchor, and thermal handles."""
    hw, ref, parts_obj = PhoenixHardware(), getattr(vessel, "reference_frame", None), getattr(vessel, "parts", None)
    all_parts = list(getattr(parts_obj, "all", ()) or ())
    clamp_parts = [getattr(c, "part", c) for c in (getattr(parts_obj, "launch_clamps", ()) or ())]
    hw.part_count = sum(1 for p in all_parts if str(getattr(p, "name", "") or "") != "launchClamp1" and not any(p == cp for cp in clamp_parts))
    hw.engines = list(getattr(parts_obj, "engines", ()) or ())
    for eng in hw.engines:
        t_lim = _num(getattr(eng, "thrust_limit", None))
        g_lim = _num(getattr(eng, "gimbal_limit", None)) if hasattr(eng, "gimbal_limit") else None
        hw.saved_engines.append((eng, bool(getattr(eng, "active", True)), t_lim if t_lim is not None else 1.0, g_lim))
    non_ab: list[tuple[_FlapHandle, str, float, float]] = []
    for cs in getattr(parts_obj, "control_surfaces", ()) or ():
        p = getattr(cs, "part", None)
        pname = str(getattr(p, "name", "") or "")
        if pname == "airbrake1":
            hw.airbrakes.append(cs)
            continue
        t_auth = _num(getattr(cs, "authority_limiter", None))
        t_ang = _num(getattr(cs, "deploy_angle", None))
        hw.saved_surfaces.append((
            cs, t_auth if t_auth is not None else 100.0,
            bool(getattr(cs, "pitch_enabled", True)), bool(getattr(cs, "roll_enabled", True)),
            bool(getattr(cs, "yaw_enabled", True)), bool(getattr(cs, "deployed", False)),
            t_ang if t_ang is not None else 0.0,
        ))
        try:
            pos = p.position(ref) if p is not None else (0.0, 0.0, 0.0)
            px, py = float(pos[0]), float(pos[1])
        except Exception:
            px, py = 0.0, 0.0
        non_ab.append((_resolve_flap_handle(cs, p, ref), pname.lower(), px, py))

    if non_ab:
        ys = [it[3] for it in non_ab]
        span_y, y_mid = max(ys) - min(ys), 0.5 * (max(ys) + min(ys))
        for handle, low, px, py in non_ab:
            is_fwd = (py > y_mid) if span_y > 1.0 else (True if any(k in low for k in ("elevon1", "elevonsmall", "-fwd")) else (False if any(k in low for k in ("elevon2", "elevonlarge", "-aft")) else py >= 0.0))
            slot_a = 0 if is_fwd else 2
            is_left = (px < 0.0) if abs(px) > 0.05 else (True if ("-l" in low or low.endswith("_l")) else (False if ("-r" in low or low.endswith("_r")) else len(hw.flank_flaps[slot_a]) <= len(hw.flank_flaps[slot_a + 1])))
            hw.flank_flaps[slot_a + (0 if is_left else 1)].append(handle)
        # Fallback Unity Scale(1,1,-1) + RotY(180) detection when ModuleControlSurface hides live mirrorDeploy:
        # if Port and Starboard have opposite zp_z (RotY 180) and either the part declares usesMirrorDeploy = true
        # (e.g. oops-pf-*) or asymmetric bbox Z-centroids sit on the SAME Z_v side, the RotY(180) twin (zp_z < 0)
        # is VAB-Mirror-inverted -> flip its leeward_sign to cancel double-inversion.
        for slot_a in (0, 2):
            if len(hw.flank_flaps[slot_a]) == 1 and len(hw.flank_flaps[slot_a + 1]) == 1:
                hl, hr = hw.flank_flaps[slot_a][0], hw.flank_flaps[slot_a + 1][0]
                if not hl.unidirectional and not hr.unidirectional and hl.zp_z * hr.zp_z < -0.5:
                    uses_mir = hl.uses_mirror_deploy or hr.uses_mirror_deploy
                    same_z_side = (
                        hl.z_mid is not None
                        and hr.z_mid is not None
                        and abs(hl.z_mid) > 0.04
                        and abs(hr.z_mid) > 0.04
                        and hl.z_mid * hr.z_mid > 0.0
                    )
                    if uses_mir or same_z_side:
                        if hr.explicit_mirror is None and hr.zp_z < 0.0:
                            inv_r = -1.0 if bool(getattr(hr.cs, "inverted", False)) else 1.0
                            hw.flank_flaps[slot_a + 1][0] = _FlapHandle(cs=hr.cs, max_angle_deg=hr.max_angle_deg, min_angle_deg=hr.min_angle_deg, leeward_sign=(1.0 if (-inv_r * hr.zp_z) >= 0.0 else -1.0), unidirectional=False, zp_z=hr.zp_z, z_mid=hr.z_mid, explicit_mirror=True, uses_mirror_deploy=hr.uses_mirror_deploy)
                        elif hl.explicit_mirror is None and hl.zp_z < 0.0:
                            inv_l = -1.0 if bool(getattr(hl.cs, "inverted", False)) else 1.0
                            hw.flank_flaps[slot_a][0] = _FlapHandle(cs=hl.cs, max_angle_deg=hl.max_angle_deg, min_angle_deg=hl.min_angle_deg, leeward_sign=(1.0 if (-inv_l * hl.zp_z) >= 0.0 else -1.0), unidirectional=False, zp_z=hl.zp_z, z_mid=hl.z_mid, explicit_mirror=True, uses_mirror_deploy=hl.uses_mirror_deploy)

    hw.anchor_part = getattr(hw.engines[0], "part", None) if hw.engines else (all_parts[-1] if all_parts else None)
    for cand in (getattr(parts_obj, "root", None), getattr(hw.airbrakes[0], "part", None) if hw.airbrakes else None, getattr(non_ab[0][0].cs, "part", None) if non_ab else None, hw.anchor_part):
        if cand is not None and not any(cand is s for s in hw.thermal_parts):
            hw.thermal_parts.append(cand)
    return hw


def _lock_flap_axes(hw: PhoenixHardware) -> None:
    if not hw.flap_axes_locked:
        for cs, *_ in hw.saved_surfaces:
            for attr in ("pitch_enabled", "roll_enabled", "yaw_enabled"):
                if hasattr(cs, attr):
                    _safe_set(cs, attr, False)
        hw.flap_axes_locked = True


def _drive_starship_flaps(hw: PhoenixHardware, fractions: tuple[float, float, float, float]) -> int:
    _lock_flap_axes(hw)
    changed = 0
    for slot_handles, frac in zip(hw.flank_flaps, fractions):
        f_clamped = max(0.0, min(1.0, float(frac)))
        for handle in slot_handles:
            cs = handle.cs
            raw_deg = ((1.0 - f_clamped) * handle.max_angle_deg) if handle.unidirectional else (handle.leeward_sign * f_clamped * handle.max_angle_deg)
            ang = round(max(handle.min_angle_deg, min(handle.max_angle_deg, raw_deg)), 2)
            prev = hw.flap_state.get(id(cs))
            if prev is not None and prev[0] is True and abs(prev[1] - ang) < 0.25:
                continue
            if prev is None or prev[0] is not True:
                if hasattr(cs, "authority_limiter"):
                    _safe_set(cs, "authority_limiter", 100.0)
                _safe_set(cs, "deployed", True)
            if hasattr(cs, "deploy_angle"):
                _safe_set(cs, "deploy_angle", ang)
            hw.flap_state[id(cs)] = (True, ang)
            changed += 1
    return changed


def _set_cached_airbrakes(hw: PhoenixHardware, want: bool) -> int:
    if hw.airbrakes_deployed == want:
        return 0
    changed = 0
    for cs in hw.airbrakes:
        if getattr(cs, "deployed", None) != want:
            _safe_set(cs, "deployed", want)
            changed += 1
    hw.airbrakes_deployed = want
    return changed


def _retract_starship_flaps(hw: PhoenixHardware) -> int:
    _lock_flap_axes(hw)
    changed = _set_cached_airbrakes(hw, False)
    for cs, *_ in hw.saved_surfaces:
        if hw.flap_state.get(id(cs)) == (False, 0.0):
            continue
        if hasattr(cs, "deploy_angle"):
            _safe_set(cs, "deploy_angle", 0.0)
        _safe_set(cs, "deployed", False)
        if hasattr(cs, "authority_limiter"):
            _safe_set(cs, "authority_limiter", 0.0)
        hw.flap_state[id(cs)] = (False, 0.0)
        changed += 1
    return changed


def _restore_cached_hardware(hw: PhoenixHardware) -> None:
    _set_cached_airbrakes(hw, False)
    for cs, auth, p_en, r_en, y_en, dep, ang in hw.saved_surfaces:
        if hasattr(cs, "deploy_angle"):
            _safe_set(cs, "deploy_angle", ang)
        _safe_set(cs, "deployed", dep)
        _safe_set(cs, "authority_limiter", auth)
        for attr, val in (("pitch_enabled", p_en), ("roll_enabled", r_en), ("yaw_enabled", y_en)):
            if hasattr(cs, attr):
                _safe_set(cs, attr, val)
    hw.flap_state.clear()
    hw.flap_axes_locked = False
    if hw.saved_engines:
        for eng, init_act, init_tlim, init_glim in hw.saved_engines:
            _safe_set(eng, "active", init_act)
            if hasattr(eng, "thrust_limit"):
                _safe_set(eng, "thrust_limit", init_tlim)
            if init_glim is not None and hasattr(eng, "gimbal_limit"):
                _safe_set(eng, "gimbal_limit", init_glim)
    else:
        for eng in hw.engines:
            for attr in ("thrust_limit", "gimbal_limit"):
                if hasattr(eng, attr):
                    _safe_set(eng, attr, 1.0)


def _calibrate_anchor(vessel, hw: PhoenixHardware, com_to_feet_m: float) -> None:
    hw.com_to_feet_ref_m, hw.anchor_to_feet_m = float(com_to_feet_m), None
    if hw.anchor_part is not None:
        try:
            if (ay := _num(hw.anchor_part.position(vessel.reference_frame)[1])) is not None:
                hw.anchor_to_feet_m = float(com_to_feet_m) + ay
        except Exception:
            pass


def track_com_to_feet_m(anchor_pos, anchor_to_feet_m: float | None, ref_com_to_feet_m: float) -> float:
    """Track live CoM-to-feet height (m) in O(1) from a cached anchor part's vessel-frame Y coordinate."""
    ref = float(ref_com_to_feet_m)
    if anchor_to_feet_m is None or anchor_pos is None:
        return ref
    try:
        ay = _num(anchor_pos[1])
    except (TypeError, IndexError):
        return ref
    if ay is None:
        return ref
    lo = max(1.0, 0.5 * ref)
    return min(max(lo, 1.75 * ref + 2.0), max(lo, -ay + float(anchor_to_feet_m)))


@dataclass
class PhoenixState:
    """Single 20 Hz guidance-tick telemetry snapshot."""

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
    anchor_pos: tuple | None
    skin_k: float


class PhoenixTelemetry:
    """20 Hz kRPC stream reader (0 read RPCs per tick) with direct-RPC fallback for mocks."""

    def __init__(self, ctx, vessel, body_frame, hw: PhoenixHardware) -> None:
        self._ctx, self._vessel, self._frame, self._hw = ctx, vessel, body_frame, hw
        self._streams: list = []
        self._get: dict = {}
        conn = getattr(ctx, "conn", None)
        if conn is not None and (getattr(conn, "supports_streams", None) is True or isinstance(conn, krpc.Connection)):
            try:
                fl = vessel.flight(body_frame)
                calls: dict = {
                    "ut": (getattr, ctx.sc, "ut"), "sit": (getattr, vessel, "situation"),
                    "pos": (vessel.position, body_frame), "vel": (vessel.velocity, body_frame),
                    "dir": (vessel.direction, body_frame), "mass": (getattr, vessel, "mass"),
                    "avail": (getattr, vessel, "available_thrust"), "thrust": (getattr, vessel, "thrust"),
                    "radar": (getattr, fl, "surface_altitude"), "drag": (getattr, fl, "drag_acceleration"),
                }
                if hw.anchor_part is not None:
                    calls["anchor"] = (hw.anchor_part.position, vessel.reference_frame)
                for idx, p in enumerate(hw.thermal_parts):
                    calls[f"skin{idx}"] = (getattr, p, "skin_temperature")
                for key, call in calls.items():
                    s = conn.add_stream(*call)
                    self._streams.append(s)
                    self._get[key] = s
                for s in self._streams:
                    s()
            except Exception:
                self.close()

    @property
    def streaming(self) -> bool:
        return bool(self._get)

    def close(self) -> None:
        streams, self._streams, self._get = self._streams, [], {}
        for s in streams:
            try:
                s.remove()
            except Exception:
                pass

    def __enter__(self) -> "PhoenixTelemetry":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    def snapshot(self) -> PhoenixState:
        if self._get:
            try:
                raw = {k: s() for k, s in self._get.items()}
                return self._build_state(raw["ut"], raw["sit"], raw["pos"], raw["vel"], raw["dir"], raw["mass"], raw["avail"], raw["thrust"], raw["radar"], raw["drag"], raw.get("anchor"), [v for k, v in raw.items() if k.startswith("skin")])
            except Exception:
                self.close()
        v, f = self._vessel, self._frame
        fl = v.flight(f)
        apos = None
        if self._hw.anchor_part is not None:
            try:
                apos = tuple(self._hw.anchor_part.position(v.reference_frame))
            except Exception:
                apos = None
        skins = []
        for p in self._hw.thermal_parts:
            try:
                skins.append(getattr(p, "skin_temperature", None))
            except Exception:
                pass
        return self._build_state(getattr(getattr(self._ctx, "sc", None), "ut", None), v.situation, v.position(f), v.velocity(f), v.direction(f), v.mass, v.available_thrust, v.thrust, getattr(fl, "surface_altitude", None), getattr(fl, "drag_acceleration", None), apos, skins)

    @staticmethod
    def _build_state(ut, sit, pos, vel, dr, mass, avail, thrust, radar, drag_raw, anchor, skins) -> PhoenixState:
        drag: Vec3 = (float(drag_raw[0]), float(drag_raw[1]), float(drag_raw[2])) if isinstance(drag_raw, (list, tuple)) and len(drag_raw) == 3 and all(_num(x) is not None for x in drag_raw) else (0.0, 0.0, 0.0)
        return PhoenixState(
            ut=_num(ut) or math.nan, sit=str(getattr(sit, "name", sit)),
            r_bf=(float(pos[0]), float(pos[1]), float(pos[2])), v_bf=(float(vel[0]), float(vel[1]), float(vel[2])),
            dir_bf=(float(dr[0]), float(dr[1]), float(dr[2])), mass=float(mass), available_thrust=float(avail),
            thrust=float(thrust), radar_m=_num(radar), drag_accel_bf=drag,
            anchor_pos=tuple(anchor) if anchor is not None else None,
            skin_k=max((x for x in (_num(s) for s in skins) if x is not None), default=0.0),
        )


def compute_belly_glide_guidance(
    r_bf: Vec3, v_bf: Vec3, r_pad_deck_bf: Vec3, r_imp_bf: Vec3 | None, skin_temp_k: float, *,
    airbrakes_deployed: bool = False, prev_aoa_deg: float = _GLIDE_BASE_AOA, prev_bank_deg: float = 0.0,
    dt_s: float = _LOOP_DT_S, foot_agl_m: float = 10_000.0,
) -> tuple[float, float, bool]:
    """Compute `(aoa_deg, bank_deg, deploy_airbrakes)` for belly-first glide (`60..88 deg` AoA, `+-15 deg` bank, `< 1100 K` airbrakes)."""
    if r_imp_bf is None:
        aoa_tgt, bank_tgt, overshoot_m = _GLIDE_BASE_AOA, 0.0, 0.0
    else:
        u_up, u_pad = unit(r_bf), unit(r_pad_deck_bf)
        v_h = sub(v_bf, scale(u_up, dot(v_bf, u_up)))
        to_pad = sub(r_pad_deck_bf, r_bf)
        u_fwd = unit(v_h) if norm(v_h) > 5.0 else unit(sub(to_pad, scale(u_up, dot(to_pad, u_up))), fallback=(0.0, 0.0, 1.0))
        u_fwd_pad = unit(sub(u_fwd, scale(u_pad, dot(u_fwd, u_pad))), fallback=u_fwd)
        err_raw = sub(r_imp_bf, r_pad_deck_bf)
        err_h = sub(err_raw, scale(u_pad, dot(err_raw, u_pad)))
        overshoot_m, cross_right_m = dot(err_h, u_fwd_pad), dot(err_h, unit(cross(u_pad, u_fwd_pad)))
        eff_over = 0.0 if abs(overshoot_m) <= 15.0 else overshoot_m
        aoa_tgt = max(_GLIDE_MIN_AOA, min(_GLIDE_MAX_AOA, _GLIDE_BASE_AOA + (0.004 if overshoot_m >= 0.0 else 0.006) * eff_over))
        bank_scale = min(1.0, max(0.0, (float(foot_agl_m) - 2000.0) / 2000.0))
        eff_cross = 0.0 if abs(cross_right_m) <= 15.0 else cross_right_m
        bank_tgt = max(-_GLIDE_MAX_BANK, min(_GLIDE_MAX_BANK, -0.0075 * eff_cross * bank_scale))
    sa, sb = 12.0 * max(0.0, float(dt_s)), 15.0 * max(0.0, float(dt_s))
    aoa = aoa_tgt if sa <= 0.0 or abs(aoa_tgt - prev_aoa_deg) <= sa else prev_aoa_deg + math.copysign(sa, aoa_tgt - prev_aoa_deg)
    bank = bank_tgt if sb <= 0.0 or abs(bank_tgt - prev_bank_deg) <= sb else prev_bank_deg + math.copysign(sb, bank_tgt - prev_bank_deg)
    want_ab = False if (float(skin_temp_k) >= _AIRBRAKE_MAX_SKIN_K or r_imp_bf is None) else (overshoot_m > (25.0 if airbrakes_deployed else 150.0))
    return (max(_GLIDE_MIN_AOA, min(_GLIDE_MAX_AOA, aoa)), max(-_GLIDE_MAX_BANK, min(_GLIDE_MAX_BANK, bank)), want_ab)


def compute_belly_glide_attitude(
    r_bf: Vec3, v_bf: Vec3, aoa_deg: float = _GLIDE_BASE_AOA, bank_deg: float = 0.0
) -> tuple[Vec3, Vec3]:
    """Return `(target_dir, u_dorsal)` in `body.reference_frame` for belly-first glide (`-Z` dorsal leeward, `+Z` belly windward)."""
    u_up, spd = unit(r_bf), norm(v_bf)
    if spd < 5.0:
        u_d = unit(sub((0.0, 1.0, 0.0), scale(u_up, u_up[1])), fallback=(0.0, 0.0, 1.0))
        return (u_up, u_d)
    u_pro = scale(v_bf, 1.0 / spd)
    v_h = sub(v_bf, scale(u_up, dot(v_bf, u_up)))
    u_fwd = unit(v_h) if norm(v_h) > 1.0 else unit(sub((0.0, 0.0, 1.0), scale(u_up, u_up[2])), fallback=(0.0, 1.0, 0.0))
    u_right = unit(cross(u_up, u_fwd))
    u_pitch_up = unit(cross(u_pro, u_right), fallback=u_up)
    b_rad = math.radians(max(-_GLIDE_MAX_BANK, min(_GLIDE_MAX_BANK, float(bank_deg))))
    u_lift = unit(add(scale(u_pitch_up, math.cos(b_rad)), scale(u_right, math.sin(b_rad))), fallback=u_pitch_up)
    a_rad = math.radians(max(0.0, min(180.0, float(aoa_deg))))
    target_dir = unit(add(scale(u_pro, math.cos(a_rad)), scale(u_lift, math.sin(a_rad))), fallback=u_up)
    u_dorsal = unit(add(scale(u_pro, -math.sin(a_rad)), scale(u_lift, math.cos(a_rad))), fallback=u_lift)
    return (target_dir, u_dorsal)


def compute_belly_glide_direction(r_bf: Vec3, v_bf: Vec3, aoa_deg: float = _GLIDE_BASE_AOA, bank_deg: float = 0.0) -> Vec3:
    """Return 3D unit nose direction pitched `+aoa_deg` skyward from `surface_prograde` and banked `bank_deg`."""
    return compute_belly_glide_attitude(r_bf, v_bf, aoa_deg, bank_deg)[0]


def _command_belly_attitude(ap, target_dir: Vec3, u_dorsal: Vec3) -> None:
    fn = getattr(ap, "set_direction_and_up", None)
    if callable(fn):
        fn(target_dir, u_dorsal, 0.0)
    else:
        ap.target_direction = target_dir
        _safe_set(ap, "up_reference", u_dorsal)
        ap.target_roll = 0.0


def compute_flip_braking_throttle(
    cur_dir: Vec3, cmd_dir: Vec3, raw_thr: float, *, min_gimbal_throttle: float = _FLIP_MIN_THR, max_err_deg: float = 35.0
) -> tuple[float, float]:
    """Return `(throttle, err_deg)` keeping `>= min_gimbal_throttle` (0.35) throughout the belly-to-tail flip."""
    return alignment_gate(cur_dir, cmd_dir, raw_thr, max_err_deg=max_err_deg, min_gimbal_throttle=min_gimbal_throttle, u_up=None)


def compute_braking_tilt_deg(foot_agl: float) -> float:
    """Return PDG braking max tilt (deg): symmetric 22 deg down to 35 m, tapering to 8 deg at 25 m."""
    return 22.0 if foot_agl >= 35.0 else (_TD_MAX_TILT if foot_agl <= _TD_ENTRY_M else _TD_MAX_TILT + 14.0 * ((float(foot_agl) - _TD_ENTRY_M) / 10.0))


def compute_touchdown_tilt_deg(foot_agl: float) -> float:
    """Return damped touchdown max tilt (deg): 8 deg at 25 m tapering linearly to 0 deg dead-vertical < 12 m."""
    return 0.0 if foot_agl <= _TD_VERT_M else (_TD_MAX_TILT if foot_agl >= _TD_ENTRY_M else _TD_MAX_TILT * ((float(foot_agl) - _TD_VERT_M) / (_TD_ENTRY_M - _TD_VERT_M)))


def compute_touchdown_command(
    foot_agl: float, v_up: float, v_horiz_vec: Vec3, u_up: Vec3, g_mag: float, max_accel: float,
    touchdown_speed: float = 1.2, *, horiz_gain: float = _TD_H_GAIN,
) -> tuple[Vec3, float]:
    """Compute `<= 25 m` damped touchdown `(cmd_dir, throttle)` with `v_down = max(touchdown_speed, 0.14 * foot_agl)`."""
    v_down = max(float(touchdown_speed), _TD_V_GAIN * max(0.0, float(foot_agl)))
    a_stop = (g_mag + max(0.0, v_up * v_up - v_down * v_down) / (2.0 * max(1.0, float(foot_agl) - 0.5))) if v_up < -v_down else 0.0
    a_up = max(0.85 * g_mag if v_up <= 0.0 else 0.25 * g_mag, min(max_accel, max(g_mag + 1.8 * (-v_down - v_up), a_stop)))
    max_tilt = compute_touchdown_tilt_deg(foot_agl)
    if max_tilt <= 0.0:
        return (unit(u_up), max(0.0, min(1.0, a_up / max(0.1, max_accel))))
    a_h = scale(v_horiz_vec, -float(horiz_gain))
    a_h_cap = min(a_up * math.tan(math.radians(max_tilt)), math.sqrt(max(0.0, max_accel * max_accel - a_up * a_up)))
    if norm(a_h) > a_h_cap and norm(a_h) > 1e-9:
        a_h = scale(a_h, a_h_cap / norm(a_h))
    a_vec = add(scale(unit(u_up), a_up), a_h)
    return (unit(a_vec, fallback=unit(u_up)), max(0.0, min(1.0, norm(a_vec) / max(0.1, max_accel))))


def _select_landing_target_deck(r_bf: Vec3, v_bf: Vec3, r_pad_deck: Vec3, foot_agl: float) -> Vec3:
    u_up = unit(r_bf)
    to_pad = sub(r_pad_deck, r_bf)
    miss_h = sub(to_pad, scale(u_up, dot(to_pad, u_up)))
    miss_m = norm(miss_h)
    max_pad_cone = max(250.0, 0.28 * max(0.0, foot_agl))
    if miss_m <= max_pad_cone:
        return r_pad_deck
    u_to_pad = scale(miss_h, 1.0 / miss_m)
    v_dn = abs(min(0.0, dot(v_bf, u_up)))
    t_brake = max(1.0, min(v_dn / 8.5 if v_dn > 15.0 else 12.0, 2.0 * max(0.0, foot_agl) / max(8.0, v_dn + 2.0)) - 2.0)
    a_h = 2.6
    v0 = dot(v_bf, u_to_pad)
    if v0 >= 0.0:
        t0 = v0 / a_h
        t_rem = max(0.0, t_brake - t0)
        safe_reach = (v0 * t_brake - 0.5 * a_h * t_brake * t_brake) if t0 >= t_brake else ((v0 * v0) / (2.0 * a_h) + 0.5 * v0 * t_rem + 0.25 * a_h * t_rem * t_rem)
    else:
        t_rem = max(0.0, t_brake - min(t_brake, (-v0) / a_h))
        safe_reach = 0.25 * a_h * t_rem * t_rem - (v0 * v0) / (2.0 * a_h)
    return scale(unit(add(r_bf, scale(u_to_pad, max(15.0, safe_reach)))), norm(r_pad_deck))


def compute_effective_foot_agl(r_bf: Vec3, r_pad_deck_bf: Vec3, com_to_feet_m: float, radar_m: float | None, apron_radius_m: float) -> float:
    """Return footpad AGL (m): surveyed pad deck inside apron, smoothly blended to live radar outside."""
    geom = (norm(r_bf) - norm(r_pad_deck_bf)) - com_to_feet_m
    if radar_m is None or not math.isfinite(radar_m):
        return max(0.0, geom)
    radar_agl, u_pad = radar_m - com_to_feet_m, unit(r_pad_deck_bf)
    diff = sub(r_bf, r_pad_deck_bf)
    h_dist, pad_r = norm(sub(diff, scale(u_pad, dot(diff, u_pad)))), max(45.0, float(apron_radius_m) * 1.25)
    pad_agl = (radar_agl if abs(radar_agl - geom) <= 10.0 else min(geom, radar_agl)) if geom < 120.0 else geom
    return max(0.0, pad_agl if h_dist <= pad_r else (1.0 - min(1.0, (h_dist - pad_r) / 15.0)) * pad_agl + min(1.0, (h_dist - pad_r) / 15.0) * radar_agl)


def rk4_atmospheric_impact(
    r_bf: Vec3, v_bf: Vec3, mu: float, omega_vec: Vec3, target_radius_m: float, *,
    drag_k: float = 0.0, radius_m: float = 600_000.0, max_time_s: float = 450.0,
) -> tuple[Vec3, float] | None:
    """Propagate `(r_bf, v_bf)` with rotating gravity + quadratic drag to `target_radius_m`."""
    r, v, t, prev_r, prev_t, kd = r_bf, v_bf, 0.0, r_bf, 0.0, max(0.0, float(drag_k))

    def acc(pos: Vec3, vel: Vec3) -> Vec3:
        a = effective_gravity_bf(pos, vel, mu, omega_vec)
        alt, spd = max(0.0, norm(pos) - radius_m), norm(vel)
        return add(a, scale(vel, -kd * math.exp(-alt / _SCALE_H_M) * spd)) if kd > 0.0 and alt < 70_000.0 and spd > 1e-3 else a

    while t < max_time_s:
        rm = norm(r)
        if rm <= target_radius_m and dot(r, v) <= 0.0:
            if t <= 0.0:
                return (r, 0.0)
            frac = max(0.0, min(1.0, (norm(prev_r) - target_radius_m) / max(1e-6, norm(prev_r) - rm)))
            return (add(prev_r, scale(sub(r, prev_r), frac)), prev_t + frac * (t - prev_t))
        dt = max(0.25, min(2.5, 0.25 * abs(rm - target_radius_m) / max(10.0, norm(v))))
        prev_r, prev_t = r, t
        k1_r, k1_v = v, acc(r, v)
        k2_r = add(v, scale(k1_v, 0.5 * dt))
        k2_v = acc(add(r, scale(k1_r, 0.5 * dt)), k2_r)
        k3_r = add(v, scale(k2_v, 0.5 * dt))
        k3_v = acc(add(r, scale(k2_r, 0.5 * dt)), k3_r)
        k4_r = add(v, scale(k3_v, dt))
        k4_v = acc(add(r, scale(k3_r, dt)), k4_r)
        r = add(r, scale(add(add(k1_r, scale(add(k2_r, k3_r), 2.0)), k4_r), dt / 6.0))
        v = add(v, scale(add(add(k1_v, scale(add(k2_v, k3_v), 2.0)), k4_v), dt / 6.0))
        t += dt
    return None


def compute_hop_boost_command(
    r_bf: Vec3, v_bf: Vec3, r_pad_deck_bf: Vec3, mu: float, omega_vec: Vec3, max_accel: float,
    apex_alt_m: float, *, drag_k: float = 0.0, radius_m: float = 600_000.0, com_to_feet_m: float = 0.0,
) -> tuple[Vec3, float, float]:
    """Compute pad-hop boost `(cmd_dir, throttle, dv_rem)` targeting `apex_alt_m` & `pad` with `AoA <= 5 deg`."""
    u_up, r_pad_mag = unit(r_bf), norm(r_pad_deck_bf)
    h_now, v_up, spd = (norm(r_bf) - r_pad_mag) - max(0.0, float(com_to_feet_m)), dot(v_bf, u_up), norm(v_bf)
    g_mag = norm(effective_gravity_bf(r_bf, v_bf, mu, omega_vec))
    dh_rem = max(0.0, float(apex_alt_m) - h_now)
    x_d = 2.0 * max(0.0, drag_k) * math.exp(-max(0.0, norm(r_bf) - radius_m + 0.5 * dh_rem) / _SCALE_H_M) * dh_rem
    drag_gain = min(1.18, math.expm1(x_d) / x_d) if x_d > 1e-6 else 1.0
    v_req = math.sqrt(2.0 * g_mag * dh_rem * drag_gain)
    dv_up = v_req - v_up
    bal_apex = h_now + (v_up * v_up) / (2.0 * max(0.1, g_mag) * drag_gain) if v_up > 0.0 else h_now
    if h_now >= apex_alt_m or bal_apex >= apex_alt_m or dv_up <= 1.0:
        return (unit(v_bf, fallback=u_up) if spd > 50.0 else u_up, 0.0, 0.0)
    dv_up_eff = max(0.0, dv_up - 1.0)
    imp = rk4_atmospheric_impact(r_bf, add(v_bf, scale(u_up, dv_up_eff)), mu, omega_vec, r_pad_mag, drag_k=drag_k, radius_m=radius_m)
    t_est = imp[1] if imp is not None else max(8.0, v_req / max(1.0, g_mag) + math.sqrt(2.0 * max(100.0, apex_alt_m) / max(1.0, g_mag)))
    imp_pos = imp[0] if imp is not None else add(r_bf, scale(sub(v_bf, scale(u_up, v_up)), t_est))
    t_burn = max(1.2, dv_up_eff / max(1.0, max_accel - g_mag))
    miss_v = sub(r_pad_deck_bf, imp_pos)
    dv_h = (0.0, 0.0, 0.0) if dv_up_eff < 20.0 else scale(sub(miss_v, scale(u_up, dot(miss_v, u_up))), 1.0 / max(4.0, (t_est + 0.5 * t_burn) * 0.90))
    dv_rem = norm(add(scale(u_up, dv_up_eff), dv_h))
    if dv_up_eff < 20.0 and spd > 50.0:
        cmd_dir = unit(v_bf, fallback=u_up)
    else:
        a_up_cmd = max(0.35 * g_mag, g_mag + dv_up_eff / t_burn)
        a_h_cmd = scale(dv_h, 1.0 / t_burn)
        a_h_lim = a_up_cmd * math.tan(math.radians(15.0))
        if norm(a_h_cmd) > a_h_lim and norm(a_h_cmd) > 1e-6:
            a_h_cmd = scale(a_h_cmd, a_h_lim / norm(a_h_cmd))
        cmd_dir = unit(add(scale(u_up, a_up_cmd), a_h_cmd), fallback=u_up)
        if spd > 50.0:
            u_v, max_rad = unit(v_bf, fallback=u_up), math.radians(_BOOST_MAX_AOA)
            ca = max(-1.0, min(1.0, dot(cmd_dir, u_v)))
            if ca < math.cos(max_rad):
                cmd_dir = unit(add(scale(u_v, math.cos(max_rad)), scale(unit(sub(cmd_dir, scale(u_v, ca))), math.sin(max_rad))), fallback=u_v)
    min_thr = max(0.75, min(1.0, 1.25 * g_mag / max(0.1, max_accel)))
    return (cmd_dir, min(1.0, min_thr + (1.0 - min_thr) * (dv_rem / 12.0)) if dv_rem < 12.0 else 1.0, dv_rem)


def _pad_deck_vector(body, pad: LandingPad, body_frame, radius_m: float) -> Vec3:
    raw = body.surface_position(pad.lat, pad.lon, body_frame)
    return scale(unit((float(raw[0]), float(raw[1]), float(raw[2]))), radius_m + float(pad.deck_alt_m))


def _engage_autopilot(ap, body_frame, target_dir: Vec3 | None = None) -> None:
    ap.reference_frame, ap.target_roll = body_frame, float("nan")
    if target_dir is not None:
        ap.target_direction = target_dir
    for name, val in (("auto_tune", True), ("time_to_peak", (1.2, 1.2, 1.2)), ("overshoot", (0.01, 0.01, 0.01)), ("target_smoothing_time", 0.06)):
        if hasattr(type(ap), name) or isinstance(getattr(ap, "__dict__", None), dict):
            _safe_set(ap, name, val)
    ap.engaged = True


def _query_impact(tr, ctx, body_frame, r_bf: Vec3, v_bf: Vec3, mu: float, omega_vec: Vec3, r_pad_mag: float, drag_k: float, radius_m: float) -> tuple[Vec3, float] | None:
    if tr is not None:
        try:
            pos, patch = tr.impact_position(body_frame), tr.impact_patch()
            if isinstance(pos, (list, tuple)) and len(pos) == 3 and patch is not None:
                pv: Vec3 = (float(pos[0]), float(pos[1]), float(pos[2]))
                t_imp = max(0.0, float(getattr(patch, "end_ut", 0.0) or 0.0) - float(ctx.sc.ut))
                if all(math.isfinite(x) for x in pv) and t_imp > 0.5:
                    return (pv, t_imp)
        except Exception:
            pass
    return rk4_atmospheric_impact(r_bf, v_bf, mu, omega_vec, r_pad_mag, drag_k=drag_k, radius_m=radius_m)


def _update_glide_flaps(hw: PhoenixHardware, dir_bf: Vec3, v_bf: Vec3, aoa_cmd: float, bank_cmd: float) -> None:
    spd = norm(v_bf)
    cur_aoa = math.degrees(math.acos(max(-1.0, min(1.0, dot(unit(dir_bf), scale(v_bf, 1.0 / spd)))))) if spd > 5.0 else aoa_cmd
    p_cmd = max(-1.0, min(1.0, (aoa_cmd - _GLIDE_BASE_AOA) / 14.0 + (aoa_cmd - cur_aoa) / 15.0))
    _drive_starship_flaps(hw, compute_starship_flap_fractions(p_cmd, max(-1.0, min(1.0, bank_cmd / _GLIDE_MAX_BANK))))


def _disarm_phoenix(ctx: FlightContext, hw: PhoenixHardware, tr=None) -> None:
    if tr is not None:
        _safe_set(tr, "always_update", False)
    _safe_set(ctx.vessel.control, "throttle", 0.0)
    _safe_set(ctx.vessel.auto_pilot, "engaged", False)
    try:
        set_smart_ass(ctx, "off")
    except Exception:
        pass
    _safe_set(ctx.vessel.control, "sas", True)
    _restore_cached_hardware(hw)
    try:
        warp.stop(ctx)
    except Exception:
        pass


def _run_flip_and_touchdown(
    ctx: FlightContext, pad: LandingPad, *, r_pad_deck: Vec3, mu: float, omega_vec: Vec3, body_frame,
    touchdown_speed: float, leg_deploy_alt_m: float, hw: PhoenixHardware, telem: PhoenixTelemetry,
    initial_dir: Vec3, initial_thr: float, initial_t_go: float,
) -> Outcome:
    v, ap, control = ctx.vessel, ctx.vessel.auto_pilot, ctx.vessel.control
    u_pad = unit(r_pad_deck)
    _set_cached_airbrakes(hw, False)
    set_smart_ass(ctx, "off")
    control.sas, control.rcs = False, True
    _engage_autopilot(ap, body_frame, initial_dir)
    st0 = telem.snapshot()
    com0 = track_com_to_feet_m(st0.anchor_pos, hw.anchor_to_feet_m, hw.com_to_feet_ref_m)
    agl0 = compute_effective_foot_agl(st0.r_bf, r_pad_deck, com0, st0.radar_m, pad.apron_radius_m)
    r_tgt_deck = _select_landing_target_deck(st0.r_bf, st0.v_bf, r_pad_deck, agl0)
    u_tgt, r_tgt_mag = unit(r_tgt_deck), norm(r_tgt_deck)
    v_aim_bf = scale(u_tgt, -AIM_DESCENT_MS)
    tail_aoa0 = math.degrees(math.acos(max(-1.0, min(1.0, dot(unit(st0.dir_bf), unit(scale(st0.v_bf, -1.0), fallback=initial_dir))))))
    flip_flaps_stowed = tail_aoa0 < _FLIP_STOW_AOA_DEG
    _retract_starship_flaps(hw) if flip_flaps_stowed else _drive_starship_flaps(hw, (0.0, 0.0, 1.0, 1.0))
    control.throttle = compute_flip_braking_throttle(st0.dir_bf, initial_dir, max(0.50, initial_thr))[0]
    record_event(ctx, "landing", f"Phoenix Flip & Burn ({pad.name})", srf_frame=body_frame)

    t_go_prev: float | None = initial_t_go
    legs_deployed, dry_since, last_air_spd, last_info = False, None, None, 0.0

    while True:
        st, now = telem.snapshot(), time.monotonic()
        com_m = track_com_to_feet_m(st.anchor_pos, hw.anchor_to_feet_m, hw.com_to_feet_ref_m)
        foot_agl = compute_effective_foot_agl(st.r_bf, r_pad_deck, com_m, st.radar_m, pad.apron_radius_m)
        u_up = unit(st.r_bf)
        v_up, spd = dot(st.v_bf, u_up), norm(st.v_bf)
        v_horiz = sub(st.v_bf, scale(u_up, v_up))

        if st.sit in ("landed", "splashed"):
            control.throttle, ap.engaged, control.sas = 0.0, False, True
            _retract_starship_flaps(hw)
            diff = sub(st.r_bf, r_pad_deck)
            miss_m = norm(sub(diff, scale(u_pad, dot(diff, u_pad))))
            imp_spd = last_air_spd if last_air_spd is not None else spd
            parts_now = len(list(getattr(getattr(v, "parts", None), "all", ()) or ()))
            hard = imp_spd > max(5.0, 2.5 * float(touchdown_speed)) or (0 < parts_now < hw.part_count)
            play_jingle("abort_warn" if hard else "touchdown")
            log.info("Phoenix touchdown at %s (miss %.1f m, %.2f m/s, parts %d/%d).", pad.name, miss_m, imp_spd, parts_now, hw.part_count)
            record_sample(ctx, "surface", force=True, srf_frame=body_frame)
            if hard:
                control.rcs = False
                return Failed(reason=f"Hard impact at {pad.name} ({imp_spd:.1f} m/s, miss {miss_m:.1f} m, parts {parts_now}/{hw.part_count}).")
            res = wait_until_settled(ctx, hold_sec=4.0)
            control.rcs = False
            return Ok(detail=f"Landed {miss_m:.1f} m from {pad.name} ({imp_spd:.2f} m/s)") if isinstance(res, Ok) else res

        last_air_spd = max(spd, abs(v_up))
        max_accel = max(0.1, st.available_thrust / max(1.0, st.mass))
        g_mag = mu / max(1.0, norm(st.r_bf) ** 2)

        if foot_agl <= _TD_ENTRY_M:
            phase = "TOUCHDOWN"
            if not flip_flaps_stowed:
                _retract_starship_flaps(hw)
                flip_flaps_stowed = True
            if not legs_deployed:
                deploy_landing_legs(v, True)
                legs_deployed = True
            cmd_dir, raw_thr = compute_touchdown_command(foot_agl, v_up, v_horiz, u_up, g_mag, max_accel, touchdown_speed)
            cmd_thr, err_deg = compute_flip_braking_throttle(st.dir_bf, cmd_dir, raw_thr)
        else:
            phase = "BRAKING"
            aim_alt = min(AIM_ALT_M, max(2.0, 0.6 * foot_agl))
            r_aim = scale(u_tgt, r_tgt_mag + com_m + aim_alt)
            cmd_dir, raw_thr, t_go = compute_pdg_command(
                st.r_bf, st.v_bf, r_aim, v_aim_bf,
                effective_gravity_bf(st.r_bf, st.v_bf, mu, omega_vec), max_accel, t_go_prev=t_go_prev,
                drag_accel_bf=scale(st.drag_accel_bf, 0.25), max_tilt_deg=compute_braking_tilt_deg(foot_agl),
                aim_alt_m=aim_alt, horiz_lead_s=1.8,
            )
            t_go_prev = t_go
            cmd_thr, err_deg = compute_flip_braking_throttle(st.dir_bf, cmd_dir, raw_thr)
            if not flip_flaps_stowed:
                tail_aoa = min(err_deg, math.degrees(math.acos(max(-1.0, min(1.0, dot(unit(st.dir_bf), unit(scale(st.v_bf, -1.0), fallback=cmd_dir)))))))
                if tail_aoa < _FLIP_STOW_AOA_DEG:
                    _retract_starship_flaps(hw)
                    flip_flaps_stowed = True
                else:
                    _drive_starship_flaps(hw, (0.0, 0.0, 1.0, 1.0))
            if not legs_deployed and (foot_agl <= leg_deploy_alt_m or t_go <= _LEG_T_GO_S):
                deploy_landing_legs(v, True)
                legs_deployed = True
                log.info("Phoenix deployed legs at %.0f m AGL (t_go %.1f s).", foot_agl, t_go)

        ap.target_direction, control.throttle = cmd_dir, cmd_thr
        if cmd_thr > 0.05 and st.thrust < 0.1:
            dry_since = now if dry_since is None else dry_since
            if (now - dry_since) >= 1.5:
                return BurnedOut(detail=f"Phoenix burnout during {phase} at {foot_agl:.0f} m AGL.")
        else:
            dry_since = None
        if (now - last_info) >= 8.0:
            log.info("Phoenix [%s]: FootAGL %.0f m | Vspd %+.1f m/s | Hspd %.1f m/s | Err %.1f deg", phase, foot_agl, v_up, norm(v_horiz), err_deg)
            last_info = now
        time.sleep(_LOOP_DT_S)


def land_phoenix_at_pad(
    ctx: FlightContext, pad: LandingPad | str = "lz_1", *, landing_engines: int | None = None,
    target_landing_twr: float = 2.5, touchdown_speed: float = 1.2, leg_deploy_alt_m: float = _LEG_ALT_M,
    deorbit: bool = False, pe_km: float = 32.0, daylight: bool = True, wait_comms: bool = True,
) -> Outcome:
    """Fly belly-first atmospheric descent, energy-gated flip, and propulsive KSC pad landing via `fsw/pdg.py`."""
    if wait_comms:
        ctx.wait_for_comms()
    target_pad = resolve_landing_pad(pad)
    v, body = ctx.vessel, ctx.vessel.orbit.body
    body_frame = body.reference_frame
    if body.name.lower() != target_pad.body.lower():
        return Failed(reason=f"Pad '{target_pad.name}' is on {target_pad.body}, but vessel is at {body.name}.")

    if deorbit:
        d_res = deorbit_to_ksc(
            ctx, pe_km=pe_km, target_lat=target_pad.lat, target_lon=target_pad.lon, target_alt_km=0.0,
            profile="capsule", descent_angles=PHOENIX_DESCENT_ANGLES, daylight=daylight,
            autowarp=getattr(ctx, "autowarp", True), wait_comms=wait_comms,
        )
        if not isinstance(d_res, Ok):
            return d_res
        v = ctx.vessel

    clear_nodes(ctx)
    set_smart_ass(ctx, "off")
    warp.stop(ctx)
    if float(v.flight(body_frame).mean_altitude) / 1000.0 > 72.0:
        if float(v.orbit.periapsis_altitude) / 1000.0 >= 70.0:
            return Failed(reason="Booster periapsis >= 70 km — pass deorbit=True or deorbit before landing.")
        if getattr(ctx, "autowarp", True):
            warp.warp_to_altitude(ctx, 72.0, falling=True, lead_s=10.0)
            v = ctx.vessel

    radius_m, mu = float(body.equatorial_radius), float(body.gravitational_parameter)
    omega_vec, g_srf = (0.0, -float(body.rotational_speed), 0.0), mu / max(1.0, radius_m * radius_m)
    r_pad_deck = _pad_deck_vector(body, target_pad, body_frame, radius_m)
    u_pad, r_pad_mag = unit(r_pad_deck), norm(r_pad_deck)

    v.control.throttle = 0.0
    hw = scan_phoenix_hardware(v)
    if not hw.engines:
        return Failed(reason="No engines found on booster for Phoenix landing.")
    pre_sel = configure_landing_engines(hw.engines, landing_engines, max(1.0, float(v.mass)) / 1000.0, g_srf, target_twr=target_landing_twr, ref_frame=v.reference_frame)
    hw.sl_landing_thrust_n = sum(_engine_sl_thrust_n(e) * float(getattr(e, "thrust_limit", 1.0)) for e in pre_sel)
    if hw.sl_landing_thrust_n / (max(1.0, float(v.mass)) * g_srf) < 1.10:
        _restore_cached_hardware(hw)
        return Failed(reason="Booster SL TWR too low (< 1.10) for propulsive Phoenix landing.")
    for eng in hw.engines:
        _safe_set(eng, "active", False)
    deploy_landing_legs(v, False)
    _retract_starship_flaps(hw)
    _calibrate_anchor(v, hw, measure_com_to_feet_m(v, legs_deployed=False))

    tr = getattr(getattr(ctx, "conn", None), "trajectories", None)
    tr = tr if (tr is not None and getattr(tr, "available", False) is True) else None
    if tr is not None:
        try:
            dp, aoa_m = tr.descent_profile, tr.DescentProfileMode.angle_of_attack
            for node, ang in zip((dp.entry, dp.high_altitude, dp.low_altitude, dp.final_approach), PHOENIX_DESCENT_ANGLES):
                node.mode, node.angle = aoa_m, float(ang)
            tr.always_update = True
            tr.set_target(body_frame, r_pad_deck, body)
        except Exception:
            tr = None

    ap, control = v.auto_pilot, v.control
    control.sas, control.rcs = False, True
    _engage_autopilot(ap, body_frame)

    aoa_cmd, bank_cmd = _GLIDE_BASE_AOA, 0.0
    preflip_armed, in_blackout, drag_k, drag_seeded, last_traj, cached_imp = False, False, 1.6e-4, False, -999.0, None
    crew_n, v_aim_bf = int(getattr(v, "crew_count", 0) or 0), scale(u_pad, -AIM_DESCENT_MS)
    record_sample(ctx, "reentry", force=True, srf_frame=body_frame)

    try:
        with PhoenixTelemetry(ctx, v, body_frame, hw) as telem:
            while True:
                st, now = telem.snapshot(), time.monotonic()
                if st.sit in ("landed", "splashed"):
                    return Failed(reason=f"Unexpected ground contact during belly-first glide ({st.sit}).")
                com_m = track_com_to_feet_m(st.anchor_pos, hw.anchor_to_feet_m, hw.com_to_feet_ref_m)
                foot_agl = compute_effective_foot_agl(st.r_bf, r_pad_deck, com_m, st.radar_m, target_pad.apron_radius_m)
                alt_m, u_up = max(0.0, norm(st.r_bf) - radius_m), unit(st.r_bf)
                v_up, spd = dot(st.v_bf, u_up), norm(st.v_bf)
                if spd > 25.0 and norm(st.drag_accel_bf) > 0.05 and (denom := math.exp(-alt_m / _SCALE_H_M) * spd * spd) > 1e-4:
                    k_inst = max(1e-5, min(2e-2, norm(st.drag_accel_bf) / denom))
                    drag_k = k_inst if not drag_seeded else (0.25 * k_inst + 0.75 * drag_k)
                    drag_seeded = True

                has_link = True if (crew_n > 0 or alt_m < 20_000.0) else bool(getattr(getattr(v, "comms", None), "can_communicate", True))
                if not in_blackout and crew_n == 0 and not has_link and 24_000.0 <= alt_m <= 58_000.0:
                    ap.engaged, control.sas = False, True
                    _safe_set(control, "sas_mode", getattr(getattr(ctx, "sc", None), "SASMode", None) and ctx.sc.SASMode.stability_assist)
                    _set_cached_airbrakes(hw, False)
                    _drive_starship_flaps(hw, compute_starship_flap_fractions(0.0, 0.0))
                    in_blackout = True
                elif in_blackout and (has_link or alt_m < 24_000.0):
                    control.sas, in_blackout = False, False
                    _engage_autopilot(ap, body_frame)

                if not preflip_armed and foot_agl < _PREFLIP_ALT_M:
                    sel = configure_landing_engines(hw.engines, landing_engines, max(1.0, st.mass) / 1000.0, mu / max(1.0, norm(st.r_bf) ** 2), target_twr=target_landing_twr, ref_frame=v.reference_frame)
                    hw.sl_landing_thrust_n = sum(_engine_sl_thrust_n(e) * float(getattr(e, "thrust_limit", 1.0)) for e in sel)
                    preflip_armed = True
                    log.info("Pre-configured %d landing engine(s) at %.0f m AGL (target TWR %.1f).", len(sel), foot_agl, target_landing_twr)

                if not in_blackout and foot_agl <= 8000.0 and v_up < -1.0:
                    avail_n = 0.5 * (st.available_thrust + hw.sl_landing_thrust_n) if st.available_thrust > 0.0 else hw.sl_landing_thrust_n
                    r_cand_deck = _select_landing_target_deck(st.r_bf, st.v_bf, r_pad_deck, foot_agl)
                    r_aim = scale(unit(r_cand_deck), norm(r_cand_deck) + com_m + AIM_ALT_M)
                    ignite, pdg_dir, thr_prev, t_go_opt, _ = should_start_braking(
                        st.r_bf, st.v_bf, r_aim, v_aim_bf, mu, omega_vec,
                        max(0.1, avail_n / max(1.0, st.mass)), drag_accel_bf=scale(st.drag_accel_bf, 0.15),
                        max_tilt_deg=compute_braking_tilt_deg(foot_agl), lead_time_s=_FLIP_LEAD_S,
                        net_reserve_frac=0.25, pnr_guard_s=4.5,
                    )
                    if ignite:
                        if not preflip_armed:
                            configure_landing_engines(hw.engines, landing_engines, max(1.0, st.mass) / 1000.0, mu / max(1.0, norm(st.r_bf) ** 2), target_twr=target_landing_twr, ref_frame=v.reference_frame)
                        return _run_flip_and_touchdown(
                            ctx, target_pad, r_pad_deck=r_pad_deck, mu=mu, omega_vec=omega_vec, body_frame=body_frame,
                            touchdown_speed=touchdown_speed, leg_deploy_alt_m=leg_deploy_alt_m, hw=hw, telem=telem,
                            initial_dir=pdg_dir, initial_thr=thr_prev, initial_t_go=t_go_opt,
                        )

                if not in_blackout:
                    if (now - last_traj) >= _TRAJ_POLL_S and alt_m <= 60_000.0:
                        cached_imp = _query_impact(tr, ctx, body_frame, st.r_bf, st.v_bf, mu, omega_vec, r_pad_mag, drag_k, radius_m)
                        last_traj = now
                    aoa_cmd, bank_cmd, want_ab = compute_belly_glide_guidance(
                        st.r_bf, st.v_bf, r_pad_deck, cached_imp[0] if cached_imp is not None else None, st.skin_k,
                        airbrakes_deployed=bool(hw.airbrakes_deployed), prev_aoa_deg=aoa_cmd, prev_bank_deg=bank_cmd,
                        dt_s=_LOOP_DT_S, foot_agl_m=foot_agl,
                    )
                    _set_cached_airbrakes(hw, want_ab and alt_m <= 45_000.0)
                    if alt_m <= 65_000.0:
                        _update_glide_flaps(hw, st.dir_bf, st.v_bf, aoa_cmd, bank_cmd)
                    tgt_dir, u_dorsal = compute_belly_glide_attitude(st.r_bf, st.v_bf, aoa_cmd, bank_cmd)
                    _command_belly_attitude(ap, tgt_dir, u_dorsal)

                record_sample(ctx, "reentry", srf_frame=body_frame)
                time.sleep(_LOOP_DT_S)
    finally:
        _disarm_phoenix(ctx, hw, tr)


def hop_phoenix_to_pad(
    ctx: FlightContext, pad: LandingPad | str = "lz_2", *, apex_alt_m: float = 2500.0,
    ascent_engines: int | None = None, landing_engines: int | None = None, target_landing_twr: float = 2.5,
    touchdown_speed: float = 1.2, leg_deploy_alt_m: float = _LEG_ALT_M, wait_comms: bool = True,
) -> Outcome:
    """Fly a Phoenix suborbital pad hop (`AoA <= 5 deg`, belly-pitch test if `apex_alt_m >= 5000`, energy-gated flip & landing)."""
    if wait_comms:
        ctx.wait_for_comms()
    target_pad = resolve_landing_pad(pad)
    v, body = ctx.vessel, ctx.vessel.orbit.body
    body_frame = body.reference_frame
    if body.name.lower() != target_pad.body.lower():
        return Failed(reason=f"Pad '{target_pad.name}' is on {target_pad.body}, but vessel is at {body.name}.")
    if (pitch_deg := float(v.flight(v.surface_reference_frame).pitch)) < 70.0:
        return Tipped(pitch_deg=pitch_deg, detail=f"Booster tilted on pad (pitch {pitch_deg:.1f} deg < 70 deg).")

    radius_m, mu = float(body.equatorial_radius), float(body.gravitational_parameter)
    omega_vec: Vec3 = (0.0, -float(body.rotational_speed), 0.0)
    r_start: Vec3 = tuple(float(x) for x in v.position(body_frame))  # type: ignore[assignment]
    r_pad_deck = _pad_deck_vector(body, target_pad, body_frame, radius_m)
    u_pad, r_pad_mag, g_local, mass_kg = unit(r_pad_deck), norm(r_pad_deck), mu / max(1.0, norm(r_start) ** 2), max(1.0, float(v.mass))

    clear_nodes(ctx)
    set_smart_ass(ctx, "off")
    warp.stop(ctx)
    v.control.throttle = 0.0
    hw = scan_phoenix_hardware(v)
    if not hw.engines:
        return Failed(reason="No engines found on booster for Phoenix hop.")
    _retract_starship_flaps(hw)
    configure_landing_engines(hw.engines, ascent_engines, mass_kg / 1000.0, g_local, target_twr=1.8 if ascent_engines is None else 99.0, ref_frame=v.reference_frame)
    for eng in hw.engines:
        if getattr(eng, "active", False) and ascent_engines is not None:
            _safe_set(eng, "thrust_limit", 1.0)
    avail_thrust = float(v.available_thrust)
    if avail_thrust / (mass_kg * g_local) < 1.15:
        _restore_cached_hardware(hw)
        return Failed(reason=f"Phoenix hop liftoff TWR {avail_thrust / (mass_kg * g_local):.2f} < 1.15.")

    _calibrate_anchor(v, hw, measure_com_to_feet_m(v))
    u_start, v_aim_bf = unit(r_start), scale(u_pad, -AIM_DESCENT_MS)
    climb_clear_m, belly_test = min(65.0, max(30.0, 0.02 * float(apex_alt_m))), float(apex_alt_m) >= _BELLY_HOP_M
    control, ap = v.control, v.auto_pilot
    control.sas = control.rcs = False
    _engage_autopilot(ap, body_frame, u_start)

    if clamps := list(getattr(getattr(v, "parts", None), "launch_clamps", ()) or ()):
        control.throttle, t0 = 0.85, time.monotonic()
        while float(getattr(v, "thrust", 0.0) or 0.0) < 0.5 * avail_thrust:
            if (time.monotonic() - t0) >= 3.0:
                control.throttle = 0.0
                _restore_cached_hardware(hw)
                return Failed(reason="Engine spool failed before clamp release (clamps held).")
            time.sleep(0.1)
        for c in clamps:
            try:
                c.release()
            except Exception:
                pass

    phase, legs_retracted, drag_k, drag_seeded = "CLIMB", not _are_legs_deployed(v), 1.6e-4, False
    aoa_cmd, bank_cmd, last_traj, cached_imp = _GLIDE_BASE_AOA, 0.0, -999.0, None
    tr = getattr(getattr(ctx, "conn", None), "trajectories", None)
    tr = tr if (tr is not None and getattr(tr, "available", False) is True) else None
    log.info("Phoenix hop -> %s (%.2f km, apex %.0f m, belly=%s).", target_pad.name, great_circle_distance_m(r_start, r_pad_deck, radius_m) / 1000.0, apex_alt_m, belly_test)

    try:
        with PhoenixTelemetry(ctx, v, body_frame, hw) as telem:
            while True:
                st, now = telem.snapshot(), time.monotonic()
                com_m = track_com_to_feet_m(st.anchor_pos, hw.anchor_to_feet_m, hw.com_to_feet_ref_m)
                foot_agl = compute_effective_foot_agl(st.r_bf, r_pad_deck, com_m, st.radar_m, target_pad.apron_radius_m)
                u_up = unit(st.r_bf)
                v_up, spd, alt_m = dot(st.v_bf, u_up), norm(st.v_bf), max(0.0, norm(st.r_bf) - radius_m)
                if spd > 25.0 and norm(st.drag_accel_bf) > 0.05 and (denom := math.exp(-alt_m / _SCALE_H_M) * spd * spd) > 1e-4:
                    k_inst = max(1e-5, min(2e-2, norm(st.drag_accel_bf) / denom))
                    drag_k = k_inst if not drag_seeded else (0.25 * k_inst + 0.75 * drag_k)
                    drag_seeded = True

                if phase == "CLIMB":
                    ap.target_direction = u_start
                    control.throttle = alignment_gate(st.dir_bf, u_start, 1.0, max_err_deg=30.0)[0]
                    if not legs_retracted and foot_agl > 20.0:
                        deploy_landing_legs(v, False)
                        legs_retracted = True
                    if (norm(st.r_bf) - norm(r_start)) >= climb_clear_m and v_up >= 10.0:
                        phase = "BOOST"
                elif phase == "BOOST":
                    cmd_dir, raw_thr, _ = compute_hop_boost_command(
                        st.r_bf, st.v_bf, r_pad_deck, mu, omega_vec, max(0.1, st.available_thrust / max(1.0, st.mass)),
                        apex_alt_m, drag_k=drag_k, radius_m=radius_m, com_to_feet_m=com_m,
                    )
                    ap.target_direction = cmd_dir
                    _, err_deg = alignment_gate(st.dir_bf, cmd_dir, raw_thr, max_err_deg=35.0)
                    if raw_thr <= 0.0 or v_up <= 0.0 or ((norm(st.r_bf) - r_pad_mag) - com_m) >= apex_alt_m or err_deg > 35.0:
                        control.throttle, control.rcs = 0.0, True
                        sel = configure_landing_engines(hw.engines, landing_engines, max(1.0, st.mass) / 1000.0, g_local, target_twr=target_landing_twr, ref_frame=v.reference_frame)
                        hw.sl_landing_thrust_n = sum(_engine_sl_thrust_n(e) * float(getattr(e, "thrust_limit", 1.0)) for e in sel)
                        phase = "COAST"
                        record_event(ctx, "coast", "Phoenix Hop MECO", srf_frame=body_frame)
                        continue
                    control.throttle = max(0.75, raw_thr)
                else:
                    if st.sit in ("landed", "splashed"):
                        return Failed(reason=f"Unexpected ground contact during Phoenix hop coast ({target_pad.name}).")
                    avail_n = 0.5 * (st.available_thrust + hw.sl_landing_thrust_n) if st.available_thrust > 0.0 else hw.sl_landing_thrust_n
                    ignite, pdg_dir, thr_prev, t_go_opt, _ = should_start_braking(
                        st.r_bf, st.v_bf, scale(u_pad, r_pad_mag + com_m + AIM_ALT_M), v_aim_bf, mu, omega_vec,
                        max(0.1, avail_n / max(1.0, st.mass)), drag_accel_bf=scale(st.drag_accel_bf, 0.15 if belly_test else 0.25),
                        max_tilt_deg=compute_braking_tilt_deg(foot_agl), lead_time_s=_FLIP_LEAD_S,
                        net_reserve_frac=0.25, pnr_guard_s=4.5,
                    )
                    if v_up < -1.0 and ignite:
                        return _run_flip_and_touchdown(
                            ctx, target_pad, r_pad_deck=r_pad_deck, mu=mu, omega_vec=omega_vec, body_frame=body_frame,
                            touchdown_speed=touchdown_speed, leg_deploy_alt_m=leg_deploy_alt_m, hw=hw, telem=telem,
                            initial_dir=pdg_dir, initial_thr=thr_prev, initial_t_go=t_go_opt,
                        )
                    if v_up > 15.0:
                        ap.target_direction = unit(st.v_bf, fallback=u_up)
                    elif belly_test and v_up < -5.0:
                        if (now - last_traj) >= _TRAJ_POLL_S:
                            cached_imp = _query_impact(tr, ctx, body_frame, st.r_bf, st.v_bf, mu, omega_vec, r_pad_mag, drag_k, radius_m)
                            last_traj = now
                        aoa_cmd, bank_cmd, want_ab = compute_belly_glide_guidance(
                            st.r_bf, st.v_bf, r_pad_deck, cached_imp[0] if cached_imp is not None else None, st.skin_k,
                            airbrakes_deployed=bool(hw.airbrakes_deployed), prev_aoa_deg=aoa_cmd, prev_bank_deg=bank_cmd,
                            dt_s=_LOOP_DT_S, foot_agl_m=foot_agl,
                        )
                        _set_cached_airbrakes(hw, want_ab)
                        _update_glide_flaps(hw, st.dir_bf, st.v_bf, aoa_cmd, bank_cmd)
                        tgt_dir, u_dorsal = compute_belly_glide_attitude(st.r_bf, st.v_bf, aoa_cmd, bank_cmd)
                        _command_belly_attitude(ap, tgt_dir, u_dorsal)
                    elif belly_test:
                        _drive_starship_flaps(hw, compute_starship_flap_fractions(0.0, 0.0))
                        to_pad = sub(r_pad_deck, st.r_bf)
                        horiz_dir = unit(sub(to_pad, scale(u_up, dot(to_pad, u_up))), fallback=u_up)
                        _command_belly_attitude(ap, horiz_dir, u_up)
                    else:
                        ap.target_direction = pdg_dir if v_up < -2.0 else u_up

                record_sample(ctx, "ascent" if phase in ("CLIMB", "BOOST") else "coast", srf_frame=body_frame)
                time.sleep(_LOOP_DT_S)
    finally:
        _disarm_phoenix(ctx, hw, tr)
