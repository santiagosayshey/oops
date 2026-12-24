"""Schema v1/v2 flight replay parser, phase auto-segmentation, multi-craft related & terrain router."""

from __future__ import annotations

import json
import math
from pathlib import Path
import re
import threading
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from tools.studio_server import (
    FLIGHTS_DIR,
    MISSIONS_DIR,
    _KERBIN_LANDMARKS,
    _latlon_alt_to_local_rh,
    _sphere_dist_bearing,
    discover_flight_files,
)

from .terrain import canonical_body_name, get_bodies_catalog, get_body_info, get_terrain_payload

_FLIGHT_ID_RE = re.compile(r"^[A-Za-z0-9._ -]+$")
_TIMESTAMP_SUFFIX_RE = re.compile(r"_\d{8}_\d{6}$")
_CHILD_SUFFIX_RE = re.compile(
    r"_(?:phoebe|s2|s1|s3|s4|disposal|lander|relay|tug|probe|sat|orbiter|rover|child|drone|tanker)(?:_[a-z0-9]+)*$",
    re.I,
)


def _num_field(rec: dict[str, Any], key: str, default: float = 0.0) -> float:
    val = rec.get(key, default)
    if val is None:
        return default
    try:
        f = float(val)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


def _opt_num(rec: dict[str, Any], *keys: str) -> float | None:
    for key in keys:
        if key in rec and rec[key] is not None:
            try:
                f = float(rec[key])
                if math.isfinite(f):
                    return f
            except (TypeError, ValueError):
                continue
    return None


def _int_field(rec: dict[str, Any], key: str, default: int = 0) -> int:
    val = rec.get(key, default)
    if val is None:
        return default
    try:
        return int(round(float(val)))
    except (TypeError, ValueError):
        return default


def _infer_mission_group(mission: str, flight_id: str) -> str:
    """Normalize mission or flight id into a shared mission_group slug (e.g. 'orion_2')."""
    base = (mission or flight_id).strip().lower()
    base = _TIMESTAMP_SUFFIX_RE.sub("", base)
    base = re.sub(r"[^a-z0-9]+", "_", base).strip("_")
    base = _CHILD_SUFFIX_RE.sub("", base).strip("_")
    return base or flight_id.lower()


def _parse_target_snapshot(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    name = str(raw.get("name") or "").strip()
    if not name and raw.get("sma") is None:
        return None
    ap_m = _opt_num(raw, "ap")
    pe_m = _opt_num(raw, "pe")
    return {
        "name": name or "Target",
        "body": canonical_body_name(raw.get("body")) if raw.get("body") else None,
        "sma": _opt_num(raw, "sma"),
        "ecc": _opt_num(raw, "ecc"),
        "inc": _opt_num(raw, "inc"),
        "lan": _opt_num(raw, "lan"),
        "argp": _opt_num(raw, "argp"),
        "ma": _opt_num(raw, "ma"),
        "ap": round(ap_m, 1) if ap_m is not None else None,
        "pe": round(pe_m, 1) if pe_m is not None else None,
        "dist_m": _opt_num(raw, "dist_m"),
    }


def _classify_sample(
    sample: dict[str, Any],
    kind: str,
    seen_orbit: bool,
) -> tuple[str, str, str, str]:
    """Return (seg_key, short_label, view_mode, body) for a single normalized sample."""
    body = sample["body"]
    info = get_body_info(body)
    atmo_m = float(info["atmo_m"])
    phase_low = (sample["phase"] or "").lower().strip()
    sit_low = (sample["sit"] or "").lower().strip()
    alt = float(sample["alt"])
    ap_km = float(sample["ap_km"])
    ecc = sample.get("ecc")

    # 1. System transfer detection (heliocentric or high-energy trans-lunar/Minmus transfer)
    transfer_words = ("transfer", "tmi", "tli", "tpi", "escape", "interplanetary", "transit_soi", "inject")
    if (
        body == "Sun"
        or any(w in phase_low for w in transfer_words)
        or (ecc is not None and ecc >= 0.85 and alt > max(atmo_m, 80_000.0))
        or (body == "Kerbin" and ap_km > 4000.0 and alt > 75_000.0)
        or (body in ("Duna", "Eve", "Jool") and ecc is not None and ecc >= 0.95)
    ):
        label = "Interplanetary Transfer" if body == "Sun" else "System Transfer"
        if "tmi" in phase_low:
            label = "TMI Transfer"
        elif "tli" in phase_low:
            label = "TLI Transfer"
        elif "return" in phase_low:
            label = "Return Transfer"
        return (f"transfer:{body}:{label}", label, "transfer", body)

    # 2. Airless body landing / hop / surface liftoff
    if atmo_m <= 0.0:
        landing_words = ("land", "hop", "descent", "liftoff", "surface", "touchdown", "braking", "eva")
        if (
            any(w in phase_low for w in landing_words)
            or sit_low in ("landed", "splashed", "pre_launch")
            or (sit_low == "sub_orbital" and alt < 35_000.0)
            or alt < 12_000.0
        ):
            label = f"{body} Hop" if "hop" in phase_low else f"{body} Landing"
            return (f"landing:{body}", label, "landing", body)
        label = f"{body} Rendezvous" if ("rendezvous" in phase_low or "dock" in phase_low) else f"{body} Orbit"
        return (f"orbital:{body}", label, "orbital", body)

    # 3. Atmospheric body: tactical surface vs orbital
    reentry_words = ("reentry", "re-entry", "chute", "parachute", "deorbit", "return_atmo")
    if any(w in phase_low for w in reentry_words):
        # While still in vacuum above atmospheric entry interface after reaching orbit,
        # keep the craft in the orbital globe view (avoids ±180° ENU wrap-around).
        if seen_orbit and alt > atmo_m * 1.05:
            return (f"orbital:{body}", f"{body} Orbit", "orbital", body)
        if alt > atmo_m * 1.15 and "deorbit" in phase_low:
            return (f"orbital:{body}", f"{body} Orbit", "orbital", body)
        return (f"tactical:{body}:reentry", "Reentry", "tactical", body)

    if kind == "aircraft":
        if alt > atmo_m * 1.15 and sit_low in ("orbiting", "sub_orbital", "escaping"):
            return (f"orbital:{body}", f"{body} Orbit", "orbital", body)
        if seen_orbit and alt <= atmo_m * 1.15:
            return (f"tactical:{body}:reentry", "Reentry", "tactical", body)
        return (f"tactical:{body}:flight", "Flight", "tactical", body)

    # Rocket / full mission on atmospheric body
    is_burning = phase_low == "burn" or sample["thr"] > 0.02 or (sample.get("thrust_kn") or 0.0) > 0.5
    orbit_words = ("orbit", "rendezvous", "dock", "station", "phasing", "coast_orbit")
    in_orbit_now = (
        (sit_low == "orbiting" and not is_burning)
        or any(w in phase_low for w in orbit_words)
    )
    if not seen_orbit:
        # Stay in tactical Ascent through atmospheric climb, suborbital coast, and circularization burn;
        # cut cleanly into Orbital view the moment circularization finishes and orbit is established.
        if in_orbit_now:
            label = f"{body} Orbit"
            if "rendezvous" in phase_low or "dock" in phase_low:
                label = f"{body} Rendezvous"
            return (f"orbital:{body}", label, "orbital", body)
        return (f"tactical:{body}:ascent", "Ascent", "tactical", body)

    # Already achieved orbit on this body: stay orbital until dropping below atmospheric entry interface
    if alt > atmo_m * 1.05 or sit_low == "orbiting" or any(w in phase_low for w in orbit_words):
        label = f"{body} Orbit"
        if "rendezvous" in phase_low or "dock" in phase_low:
            label = f"{body} Rendezvous"
        return (f"orbital:{body}", label, "orbital", body)

    return (f"tactical:{body}:reentry", "Reentry", "tactical", body)


def segment_flight_phases(samples: list[dict[str, Any]], kind: str) -> list[dict[str, Any]]:
    """Auto-segment flight samples into numbered phase pills with recommended 3D view modes."""
    if not samples:
        return []

    raw_runs: list[dict[str, Any]] = []
    seen_orbit = False

    for idx, smp in enumerate(samples):
        seg_key, short_label, view_mode, body = _classify_sample(smp, kind, seen_orbit)
        if view_mode in ("orbital", "transfer"):
            seen_orbit = True

        if raw_runs and raw_runs[-1]["seg_key"] == seg_key:
            raw_runs[-1]["sample_end"] = idx
        else:
            raw_runs.append(
                {
                    "seg_key": seg_key,
                    "short_label": short_label,
                    "view_mode": view_mode,
                    "body": body,
                    "sample_start": idx,
                    "sample_end": idx,
                }
            )

    # Absorb tiny transient flickers (<3 samples and <5s duration) on the same body
    merged: list[dict[str, Any]] = []
    for run in raw_runs:
        s0 = samples[run["sample_start"]]
        s1 = samples[run["sample_end"]]
        count = run["sample_end"] - run["sample_start"] + 1
        dur = float(s1["t"]) - float(s0["t"])
        if (
            merged
            and count < 3
            and dur < 5.0
            and merged[-1]["body"] == run["body"]
            and len(raw_runs) > 1
        ):
            merged[-1]["sample_end"] = run["sample_end"]
            continue
        if merged and merged[-1]["seg_key"] == run["seg_key"]:
            merged[-1]["sample_end"] = run["sample_end"]
        else:
            merged.append(run)

    # Also absorb a tiny leading sliver if the second run shares the same body and is much larger
    if len(merged) >= 2:
        first = merged[0]
        second = merged[1]
        c0 = first["sample_end"] - first["sample_start"] + 1
        d0 = float(samples[first["sample_end"]]["t"]) - float(samples[first["sample_start"]]["t"])
        if c0 < 3 and d0 < 5.0 and first["body"] == second["body"]:
            second["sample_start"] = first["sample_start"]
            merged.pop(0)

    out: list[dict[str, Any]] = []
    for i, run in enumerate(merged, start=1):
        i0 = run["sample_start"]
        i1 = run["sample_end"]
        s0 = samples[i0]
        s1 = samples[i1]
        has_burns = any(
            (samples[k]["thr"] > 0.02 or (samples[k].get("thrust_kn") or 0.0) > 0.1)
            for k in range(i0, i1 + 1)
        )
        has_kepler = any(samples[k].get("sma") is not None for k in range(i0, i1 + 1))
        slug = re.sub(r"[^a-z0-9]+", "_", run["short_label"].lower()).strip("_") or "phase"
        out.append(
            {
                "id": f"p{i:02d}_{slug}",
                "index": i,
                "label": f"{i:02d} {run['short_label']}",
                "short_label": run["short_label"],
                "view_mode": run["view_mode"],
                "body": run["body"],
                "t_start": round(float(s0["t"]), 3),
                "t_end": round(float(s1["t"]), 3),
                "ut_start": round(float(s0["ut"]), 3),
                "ut_end": round(float(s1["ut"]), 3),
                "sample_start": i0,
                "sample_end": i1,
                "sample_count": i1 - i0 + 1,
                "has_burns": has_burns,
                "has_kepler": has_kepler,
            }
        )
    return out


def parse_flight_v2(flight_path: Path, *, include_series: bool = True) -> dict[str, Any]:
    """Parse Schema v1 or v2 flight JSONL into summary, phases, 3D tracks, events, and landmarks."""
    flight_id = flight_path.stem
    st = flight_path.stat()
    meta_raw: dict[str, Any] = {}
    raw_samples: list[dict[str, Any]] = []
    raw_events: list[dict[str, Any]] = []

    with flight_path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            s = line.strip()
            if not s:
                continue
            try:
                rec = json.loads(s)
            except ValueError:
                continue
            if not isinstance(rec, dict):
                continue
            rtype = rec.get("type")
            if rtype == "meta" and not meta_raw:
                meta_raw = rec
            elif rtype == "sample":
                raw_samples.append(rec)
            elif rtype == "event":
                raw_events.append(rec)

    schema_ver = int(meta_raw.get("schema") or meta_raw.get("version") or 1)
    first_s = raw_samples[0] if raw_samples else {}
    last_s = raw_samples[-1] if raw_samples else {}

    meta_body = canonical_body_name(str(meta_raw.get("body") or first_s.get("body") or "Kerbin"))
    body_info = get_body_info(meta_body)
    body_radius_m = _num_field(meta_raw, "body_radius_m", float(body_info["radius_m"]))
    if body_radius_m <= 1000.0:
        body_radius_m = float(body_info["radius_m"])

    origin_lat = _num_field(meta_raw, "origin_lat", _num_field(first_s, "lat", -0.0486))
    origin_lon = _num_field(meta_raw, "origin_lon", _num_field(first_s, "lon", -74.7244))
    origin_alt = _num_field(meta_raw, "origin_alt", _num_field(first_s, "alt", 0.0))

    kind_raw = str(meta_raw.get("kind") or "aircraft").lower().strip()
    if kind_raw == "mission":
        kind = "mission"
    elif kind_raw == "rocket":
        kind = "rocket"
    else:
        kind = "aircraft"

    mission = str(meta_raw.get("mission") or flight_id)
    mission_group = str(meta_raw.get("mission_group") or _infer_mission_group(mission, flight_id))
    vessel = str(meta_raw.get("vessel") or mission)
    started_at = str(meta_raw.get("started_at") or "")
    ut_start = _num_field(meta_raw, "ut_start", _num_field(first_s, "ut", 0.0))
    ut_end = _num_field(last_s, "ut", ut_start)

    phase_names: list[str] = []
    phase_names_seen: set[str] = set()
    bodies_seen: list[str] = []
    bodies_set: set[str] = set()

    max_alt_m = 0.0
    max_spd_ms = 0.0
    cum_dist_m = 0.0
    prev_lat: float | None = None
    prev_lon: float | None = None
    prev_body: str | None = None
    t_first: float | None = None
    t_last: float | None = None

    samples_out: list[dict[str, Any]] = []
    min_x = min_y = min_z = float("inf")
    max_x = max_y = max_z = float("-inf")

    for rec in raw_samples:
        t_val = _num_field(rec, "t", 0.0)
        ut_val = _num_field(rec, "ut", ut_start + t_val if ut_start > 0 else t_val)
        if t_first is None:
            t_first = t_val
        t_last = t_val
        if ut_val > ut_end:
            ut_end = ut_val

        s_body = canonical_body_name(str(rec.get("body") or meta_body))
        if s_body not in bodies_set:
            bodies_set.add(s_body)
            bodies_seen.append(s_body)
        s_body_radius = float(get_body_info(s_body)["radius_m"])

        lat = _num_field(rec, "lat", origin_lat)
        lon = _num_field(rec, "lon", origin_lon)
        alt = _num_field(rec, "alt", origin_alt)
        radar_opt = _opt_num(rec, "radar", "agl")
        agl = radar_opt if radar_opt is not None else max(0.0, alt)
        spd = _num_field(rec, "spd", _num_field(rec, "vel", 0.0))
        ospd_opt = _opt_num(rec, "ospd", "vel")
        ospd = ospd_opt if ospd_opt is not None else spd
        phase = str(rec.get("phase") or "")
        if phase and phase not in phase_names_seen:
            phase_names_seen.add(phase)
            phase_names.append(phase)

        if alt > max_alt_m:
            max_alt_m = alt
        if max(spd, ospd) > max_spd_ms:
            max_spd_ms = max(spd, ospd)
        if prev_lat is not None and prev_lon is not None and prev_body == s_body:
            step_m, _ = _sphere_dist_bearing(prev_lat, prev_lon, lat, lon, s_body_radius)
            cum_dist_m += step_m
        prev_lat, prev_lon, prev_body = lat, lon, s_body

        if include_series:
            x, y, z = _latlon_alt_to_local_rh(lat, lon, alt, origin_lat, origin_lon, body_radius_m)
            terrain_y = round(alt - agl, 2)
            if s_body == meta_body:
                if x < min_x:
                    min_x = x
                if x > max_x:
                    max_x = x
                if y < min_y:
                    min_y = y
                if y > max_y:
                    max_y = y
                if z < min_z:
                    min_z = z
                if z > max_z:
                    max_z = z

            # Normalize v1 & v2 fields gracefully
            vs_opt = _opt_num(rec, "vspd", "vs")
            vs_val = vs_opt if vs_opt is not None else 0.0

            q_kpa_opt = _opt_num(rec, "q_kpa")
            if q_kpa_opt is not None:
                q_pa_val = q_kpa_opt * 1000.0
            else:
                q_pa_val = _num_field(rec, "q_pa", 0.0)

            ap_km_opt = _opt_num(rec, "ap_km")
            if ap_km_opt is not None:
                ap_km_val = ap_km_opt
            else:
                ap_m_opt = _opt_num(rec, "ap")
                ap_km_val = (ap_m_opt / 1000.0) if ap_m_opt is not None else 0.0

            pe_km_opt = _opt_num(rec, "pe_km")
            if pe_km_opt is not None:
                pe_km_val = pe_km_opt
            else:
                pe_m_opt = _opt_num(rec, "pe")
                pe_km_val = (pe_m_opt / 1000.0) if pe_m_opt is not None else 0.0

            samples_out.append(
                {
                    "t": round(t_val, 3),
                    "ut": round(ut_val, 3),
                    "phase": phase,
                    "body": s_body,
                    "sit": str(rec.get("sit") or ""),
                    "lat": round(lat, 6),
                    "lon": round(lon, 6),
                    "alt": round(alt, 2),
                    "agl": round(agl, 2),
                    "terrain_y": terrain_y,
                    "x": x,
                    "y": y,
                    "z": z,
                    "dist_km": round(cum_dist_m / 1000.0, 4),
                    "spd": round(spd, 2),
                    "ospd": round(ospd, 2),
                    "hspd": round(_num_field(rec, "hspd", spd), 2),
                    "vs": round(vs_val, 2),
                    "mach": round(_num_field(rec, "mach", 0.0), 3),
                    "ias": _opt_num(rec, "ias"),
                    "hdg": round(_num_field(rec, "hdg", 0.0), 2),
                    "pitch": round(_num_field(rec, "pitch", 0.0), 2),
                    "roll": round(_num_field(rec, "roll", 0.0), 2),
                    "aoa": round(_num_field(rec, "aoa", 0.0), 2),
                    "q_pa": round(q_pa_val, 1),
                    "g": _opt_num(rec, "g"),
                    "skin_k": _opt_num(rec, "skin_k"),
                    "thr": round(_num_field(rec, "thr", 0.0), 3),
                    "thrust_kn": _opt_num(rec, "thrust_kn"),
                    "dv": _opt_num(rec, "dv"),
                    "fuel": round(_num_field(rec, "fuel", 0.0), 2),
                    "fuel_pct": _opt_num(rec, "fuel_pct"),
                    "ec_pct": _opt_num(rec, "ec_pct"),
                    "warp": max(1, _int_field(rec, "warp", 1)),
                    "biome": str(rec.get("biome") or ""),
                    "gear": bool(rec.get("gear", False)),
                    "ap_km": round(ap_km_val, 3),
                    "pe_km": round(pe_km_val, 3),
                    "stage": _int_field(rec, "stage", 0),
                    "sma": _opt_num(rec, "sma"),
                    "ecc": _opt_num(rec, "ecc"),
                    "inc": _opt_num(rec, "inc"),
                    "lan": _opt_num(rec, "lan"),
                    "argp": _opt_num(rec, "argp"),
                    "ma": _opt_num(rec, "ma"),
                    "ta": _opt_num(rec, "ta"),
                    "tgt": _parse_target_snapshot(rec.get("tgt")),
                }
            )

    if not bodies_seen:
        bodies_seen = [meta_body]

    duration_s = round(
        max(0.0, (t_last - t_first)) if (t_first is not None and t_last is not None) else 0.0,
        2,
    )
    summary = {
        "id": flight_id,
        "schema": schema_ver,
        "mission": mission,
        "mission_group": mission_group,
        "vessel": vessel,
        "kind": kind,
        "body": meta_body,
        "bodies": bodies_seen,
        "started_at": started_at,
        "ut_start": round(ut_start, 3),
        "ut_end": round(ut_end, 3),
        "mtime": st.st_mtime,
        "duration_s": duration_s,
        "sample_count": len(raw_samples),
        "event_count": len(raw_events),
        "max_alt_m": round(max_alt_m, 1),
        "max_spd_ms": round(max_spd_ms, 1),
        "distance_km": round(cum_dist_m / 1000.0, 2),
        "phases": phase_names,
    }
    if not include_series:
        return summary

    flight_phases = segment_flight_phases(samples_out, kind)
    summary["phase_count"] = len(flight_phases)

    # Project events
    events_out: list[dict[str, Any]] = []
    for ev in raw_events:
        t_ev = _num_field(ev, "t", 0.0)
        ev_body = canonical_body_name(str(ev.get("body") or meta_body))
        has_geo = ev.get("lat") is not None and ev.get("lon") is not None
        nearest = min(samples_out, key=lambda s: abs(s["t"] - t_ev)) if samples_out else None

        if has_geo:
            ev_lat = _num_field(ev, "lat", origin_lat)
            ev_lon = _num_field(ev, "lon", origin_lon)
            ev_alt = _num_field(ev, "alt", origin_alt)
            ex, ey, ez = _latlon_alt_to_local_rh(
                ev_lat, ev_lon, ev_alt, origin_lat, origin_lon, body_radius_m
            )
            ev_dist_km = nearest["dist_km"] if nearest else 0.0
            if not ev.get("body") and nearest:
                ev_body = nearest["body"]
        elif nearest is not None:
            ev_lat, ev_lon, ev_alt = nearest["lat"], nearest["lon"], nearest["alt"]
            ex, ey, ez = nearest["x"], nearest["y"], nearest["z"]
            ev_dist_km = nearest["dist_km"]
            ev_body = nearest["body"]
        else:
            ev_lat, ev_lon, ev_alt = origin_lat, origin_lon, origin_alt
            ex, ey, ez = 0.0, round(origin_alt, 2), 0.0
            ev_dist_km = 0.0

        label_str = str(ev.get("label") or "Event")
        cat_raw = ev.get("category")
        if isinstance(cat_raw, str) and cat_raw.strip():
            ev_category = cat_raw.strip().lower()
        else:
            ev_category = "biome" if label_str.startswith("Biome:") else "behavior"

        events_out.append(
            {
                "t": round(t_ev, 3),
                "ut": round(_num_field(ev, "ut", nearest["ut"] if nearest else ut_start + t_ev), 3),
                "phase": str(ev.get("phase") or (nearest["phase"] if nearest else "")),
                "body": ev_body,
                "label": label_str,
                "category": ev_category,
                "lat": round(ev_lat, 6),
                "lon": round(ev_lon, 6),
                "alt": round(ev_alt, 2),
                "radar": _opt_num(ev, "radar", "agl"),
                "spd": _opt_num(ev, "spd"),
                "mach": _opt_num(ev, "mach"),
                "ap": _opt_num(ev, "ap"),
                "pe": _opt_num(ev, "pe"),
                "x": ex,
                "y": ey,
                "z": ez,
                "dist_km": ev_dist_km,
            }
        )

    if not samples_out or not math.isfinite(min_x):
        min_x = max_x = 0.0
        min_y = max_y = round(origin_alt, 2)
        min_z = max_z = 0.0

    span_x = max_x - min_x
    span_y = max_y - min_y
    span_z = max_z - min_z
    horiz_span = math.hypot(span_x, span_z)
    bounds = {
        "min": [round(min_x, 2), round(min_y, 2), round(min_z, 2)],
        "max": [round(max_x, 2), round(max_y, 2), round(max_z, 2)],
        "center": [
            round((min_x + max_x) * 0.5, 2),
            round((min_y + max_y) * 0.5, 2),
            round((min_z + max_z) * 0.5, 2),
        ],
        "span_m": round(max(span_x, span_y, span_z, 100.0), 2),
        "horiz_span_m": round(max(horiz_span, 100.0), 2),
    }

    # Nearby Kerbin runways / launch pad in local ENU coordinates
    landmarks_out: list[dict[str, Any]] = []
    if meta_body.lower() == "kerbin":
        cx = (min_x + max_x) * 0.5
        cz = (min_z + max_z) * 0.5
        max_range_m = max(65000.0, horiz_span * 0.85 + 45000.0)
        kerbin_samples = [smp for smp in samples_out if smp["body"].lower() == "kerbin"]

        def _check_visited(lx: float, lz: float, alt_m: float) -> bool:
            for smp in kerbin_samples:
                d_h = math.hypot(smp["x"] - lx, smp["z"] - lz)
                if (d_h <= 6000.0 and smp["y"] <= alt_m + 1200.0) or (
                    d_h <= 2500.0 and smp["y"] <= alt_m + 2500.0
                ):
                    return True
            return False

        for lm in _KERBIN_LANDMARKS:
            if lm["type"] == "runway":
                sx, sy, sz = _latlon_alt_to_local_rh(
                    lm["start_lat"], lm["start_lon"], lm["alt_m"], origin_lat, origin_lon, body_radius_m
                )
                ex, ey, ez = _latlon_alt_to_local_rh(
                    lm["end_lat"], lm["end_lon"], lm["alt_m"], origin_lat, origin_lon, body_radius_m
                )
                mx, my, mz = round((sx + ex) * 0.5, 2), round((sy + ey) * 0.5, 2), round((sz + ez) * 0.5, 2)
                if math.hypot(mx - cx, mz - cz) > max_range_m:
                    continue
                length_m = round(math.hypot(ex - sx, ez - sz), 1)
                visited = _check_visited(mx, mz, lm["alt_m"])
                approaching = kind == "aircraft" and visited
                default_visible = visited and (kind == "aircraft")
                landmarks_out.append(
                    {
                        "id": lm["id"],
                        "type": "runway",
                        "name": lm["name"],
                        "start": [sx, sy, sz],
                        "end": [ex, ey, ez],
                        "pos": [mx, my, mz],
                        "width_m": lm["width_m"],
                        "length_m": length_m,
                        "heading_deg": lm["heading_deg"],
                        "ends": lm["ends"],
                        "glideslope_deg": 3.0,
                        "approaching": approaching,
                        "visited": visited,
                        "default_visible": default_visible,
                    }
                )
            elif lm["type"] == "pad":
                px, py, pz = _latlon_alt_to_local_rh(
                    lm["lat"], lm["lon"], lm["alt_m"], origin_lat, origin_lon, body_radius_m
                )
                if math.hypot(px - cx, pz - cz) > max_range_m:
                    continue
                visited = _check_visited(px, pz, lm["alt_m"])
                default_visible = visited and (kind in ("rocket", "mission"))
                landmarks_out.append(
                    {
                        "id": lm["id"],
                        "type": "pad",
                        "name": lm["name"],
                        "pos": [px, py, pz],
                        "radius_m": lm["radius_m"],
                        "visited": visited,
                        "default_visible": default_visible,
                    }
                )

    meta_out = {
        "version": schema_ver,
        "schema": schema_ver,
        "mission": mission,
        "mission_group": mission_group,
        "vessel": vessel,
        "kind": kind,
        "body": meta_body,
        "body_radius_m": body_radius_m,
        "started_at": started_at,
        "ut_start": round(ut_start, 3),
        "origin_lat": round(origin_lat, 6),
        "origin_lon": round(origin_lon, 6),
        "origin_alt": round(origin_alt, 2),
    }
    return {
        "id": flight_id,
        "meta": meta_out,
        "summary": summary,
        "bodies": bodies_seen,
        "phases": flight_phases,
        "bounds": bounds,
        "landmarks": landmarks_out,
        "samples": samples_out,
        "events": events_out,
    }


class FlightStore:
    """Thread-safe mtime-cached flight summary & document provider."""

    def __init__(
        self,
        flights_dir: Path | None = None,
        *,
        missions_dir: Path | None = None,
    ) -> None:
        self._explicit_flights_dir = flights_dir
        self._explicit_missions_dir = missions_dir
        self._lock = threading.Lock()
        self._summary_cache: dict[Path, tuple[float, int, dict[str, Any]]] = {}

    def _iter_flight_files(self) -> list[Path]:
        if self._explicit_flights_dir is not None and self._explicit_missions_dir is None:
            if not self._explicit_flights_dir.is_dir():
                return []
            folder_resolved = self._explicit_flights_dir.resolve()
            out: list[Path] = []
            for fp in sorted(self._explicit_flights_dir.glob("*.jsonl")):
                if not fp.is_file():
                    continue
                try:
                    if not fp.resolve().is_relative_to(folder_resolved):
                        continue
                except OSError:
                    continue
                out.append(fp)
            return out

        if self._explicit_missions_dir is not None:
            return discover_flight_files(
                missions_dir=self._explicit_missions_dir,
                legacy_flights_dir=self._explicit_flights_dir,
                include_legacy=self._explicit_flights_dir is not None,
            )

        return discover_flight_files(
            missions_dir=MISSIONS_DIR,
            legacy_flights_dir=FLIGHTS_DIR,
            include_legacy=True,
        )

    def _resolve_flight_path(self, flight_id: str) -> Path | None:
        if "\x00" in flight_id:
            return None
        trimmed = flight_id.rstrip("/")
        clean = trimmed[:-6] if trimmed.lower().endswith(".jsonl") else trimmed
        if not clean or ".." in clean or "/" in clean or "\\" in clean or not _FLIGHT_ID_RE.match(clean):
            return None
        for fp in self._iter_flight_files():
            if fp.stem == clean:
                return fp
        return None

    def list_flights(self) -> list[dict[str, Any]]:
        files = self._iter_flight_files()
        seen = set(files)
        with self._lock:
            for stale in list(self._summary_cache):
                if stale not in seen:
                    self._summary_cache.pop(stale, None)

        out: list[dict[str, Any]] = []
        for fp in files:
            try:
                st = fp.stat()
            except OSError:
                continue
            cached_summary: dict[str, Any] | None = None
            with self._lock:
                cached = self._summary_cache.get(fp)
                if cached is not None and cached[0] == st.st_mtime and cached[1] == st.st_size:
                    cached_summary = cached[2]
            if cached_summary is not None:
                out.append(cached_summary)
                continue
            try:
                summary = parse_flight_v2(fp, include_series=False)
            except OSError:
                continue
            with self._lock:
                self._summary_cache[fp] = (st.st_mtime, st.st_size, summary)
            out.append(summary)

        out.sort(key=lambda r: (r.get("started_at") or "", r.get("mtime", 0.0)), reverse=True)
        return out

    def get_flight(self, flight_id: str) -> dict[str, Any] | None:
        target = self._resolve_flight_path(flight_id)
        if target is None:
            return None
        return parse_flight_v2(target, include_series=True)

    def get_related(self, flight_id: str) -> dict[str, Any] | None:
        all_flights = self.list_flights()
        clean = flight_id.rstrip("/")
        if clean.lower().endswith(".jsonl"):
            clean = clean[:-6]
        primary = next((f for f in all_flights if f["id"] == clean), None)
        if primary is None:
            return None

        mg = str(primary.get("mission_group") or "")
        u0 = float(primary.get("ut_start") or 0.0)
        u1 = float(primary.get("ut_end") or u0)
        pad_s = 60.0

        related: list[dict[str, Any]] = []
        for other in all_flights:
            if other["id"] == primary["id"]:
                continue
            o_mg = str(other.get("mission_group") or "")
            ou0 = float(other.get("ut_start") or 0.0)
            ou1 = float(other.get("ut_end") or ou0)

            same_group = bool(mg and o_mg and mg == o_mg)
            overlap_s = 0.0
            ut_overlap = False
            if u0 > 0.0 and ou0 > 0.0:
                lo = max(u0, ou0)
                hi = min(u1, ou1)
                if hi + pad_s >= lo:
                    ut_overlap = True
                    overlap_s = max(0.0, hi - lo)

            if not same_group and not ut_overlap:
                continue

            reason = "group+ut" if (same_group and ut_overlap) else ("group" if same_group else "ut")
            related.append(
                {
                    "id": other["id"],
                    "name": other["mission"],
                    "mission": other["mission"],
                    "vessel": other["vessel"],
                    "body": other["body"],
                    "bodies": other.get("bodies", [other["body"]]),
                    "mission_group": o_mg,
                    "ut_start": ou0,
                    "ut_end": ou1,
                    "duration_s": other["duration_s"],
                    "overlap_s": round(overlap_s, 1),
                    "match_reason": reason,
                }
            )

        related.sort(key=lambda r: (r["overlap_s"] > 0, r["overlap_s"], r["ut_start"]), reverse=True)
        return {
            "flight_id": primary["id"],
            "mission_group": mg,
            "ut_start": u0,
            "ut_end": u1,
            "related": related,
        }


def create_flights_router(store: FlightStore | None = None) -> APIRouter:
    """Build FastAPI router exposing V5.1 flight replay, related craft, and SCANsat terrain APIs."""
    flight_store = store or FlightStore()
    router = APIRouter(prefix="/api", tags=["flights"])

    @router.get("/flights")
    def api_flights() -> dict[str, Any]:
        return {"flights": flight_store.list_flights()}

    @router.get("/flights/{flight_id}/related")
    def api_flights_related(flight_id: str) -> dict[str, Any]:
        rel = flight_store.get_related(flight_id)
        if rel is None:
            raise HTTPException(status_code=404, detail=f"Flight '{flight_id}' not found")
        return rel

    @router.get("/flight/{flight_id}/related")
    def api_flight_related_alias(flight_id: str) -> dict[str, Any]:
        rel = flight_store.get_related(flight_id)
        if rel is None:
            raise HTTPException(status_code=404, detail=f"Flight '{flight_id}' not found")
        return rel

    @router.get("/flights/{flight_id}")
    def api_flights_detail(flight_id: str) -> dict[str, Any]:
        flight = flight_store.get_flight(flight_id)
        if flight is None:
            raise HTTPException(status_code=404, detail=f"Flight '{flight_id}' not found")
        return flight

    @router.get("/flight/{flight_id:path}")
    def api_flight_detail_legacy(flight_id: str) -> dict[str, Any]:
        flight = flight_store.get_flight(flight_id)
        if flight is None:
            raise HTTPException(status_code=404, detail=f"Flight '{flight_id}' not found")
        return flight

    @router.get("/terrain")
    def api_terrain_catalog() -> JSONResponse:
        return JSONResponse(
            content=get_bodies_catalog(),
            headers={"Cache-Control": "public, max-age=300"},
        )

    @router.get("/terrain/{body}")
    def api_terrain_body(body: str) -> JSONResponse:
        payload = get_terrain_payload(body)
        return JSONResponse(
            content=payload,
            headers={"Cache-Control": "public, max-age=300"},
        )

    return router
