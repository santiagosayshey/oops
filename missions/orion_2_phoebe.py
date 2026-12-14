"""Orion 2 Phoebe — Crewed (Bob + Bill) 3-Biome Minmus Hopper (Flats -> Greater Flats -> Midlands) & LOR.

Single-vessel child script run after operator transfers Bob + Bill into Phoebe 2 and undocks from
Orion 2 in 45 km polar Minmus LOR park orbit:
  1. prepare_descent: verify crewed Phoebe 2 solo (min_crew=2), control from Mk2 Lander Can, deploy
     4x SP-L solar arrays (solo Communotron 16-S omni is always active), safe Spark, arm Descent Terrier.
  2. land_minmus: targeted sunlit & in-plane Minmus 'Flats' landing (100% untouched lakebed).
  3. surface_science_and_eva: dual-copy surface science (all 7 instruments) into Phoebe 2's 2x
     ScienceBox + Bob & Bill EVA handover (Surface Sample x2, EVA Report, EVA Science / Flag,
     Breaking Ground kit from SEQ-24 Cargo Storage Unit, Bob resets SC-9001R/Goo, min_crew=2 check).
  4. hop_1_greater_flats (Descent LF >= 150 & Terrier-only KER dV >= 650 m/s): hop via 15 km polar
     orbit on Descent Stage (no EP-18 sep), in-plane (<= 12 deg) & sunlit 'Greater Flats' landing
     (Descent LF >= 85 & Terrier dV >= 420 m/s), dual-copy science + Bob/Bill EVA.
  5. hop_2_midlands (Descent LF >= 150 & Terrier-only KER dV >= 650 m/s): hop via 15 km polar orbit
     on Descent Stage, in-plane (<= 12 deg) & sunlit 'Midlands' (fallback 'Lowlands') strictly within
     |lat| <= 55 deg (continuous 24/7 Iris-Minmus 1/2/3 relay coverage), dual-copy science + EVA.
  6. ascent_liftoff: analytical zero-plane-change surface launch window wait, exact orbital tangent
     azimuth t_hat = cross(h_hat, r_hat), mandatory CommNet check strictly BEFORE EP-18 separation
     (recomputing heading if wait > 30 s), control-before-decouple EP-18, arm Spark, liftoff to 20 km.
  7. lor_dock: upward Minmus LOR rendezvous (20 -> 45 km, 50 m standoff) & hard-dock with Orion 2 ->
     transfer Bob + Bill + all science back to Athena 2 (verify 0 stored data on Phoebe 2), undock.
  8. impact_disposal: zero-debris Minmus impact of EMPTY Phoebe 2 Ascent Stage (strict max_crew=0, Pe -5 km).
"""

from __future__ import annotations

import math
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import (
    BAROMETER,
    CREW_REPORT,
    GOO,
    GRAVIOLI,
    KEEP,
    MATERIALS,
    Mission,
    SEISMOMETER,
    THERMOMETER,
    find_vessel_in_soi,
    pick_flat_site,
    warp_to,
)
from fsw.log import get_logger

log = get_logger("orion_2_phoebe")

ORION_QUERY = "Orion 2"
DESCENT_TANK_NAMES = ("Rockomax8BW", "externalTankCapsule")
HOP_ORBIT_ALT_KM = 15.0
HOP_MIN_LF = 150.0  # Explicit Descent-Stage LF floor before starting a hop liftoff.
HOP_MIN_DV_MS = 650.0  # Explicit Terrier-only KER dV floor before starting a hop liftoff.
HOP_LAND_MIN_LF = 85.0  # Explicit Descent-Stage LF floor before committing to descent from 15 km.
HOP_LAND_MIN_DV_MS = 420.0  # Explicit Terrier-only KER dV floor before committing to descent.
HOP_POLAR_HEADING_DEG = 5.0  # 85 deg polar hop orbit (overflies Greater Flats & Midlands).
LAND_IN_PLANE_MAX_DEG = 12.0  # Max site out-of-plane angle before committing MechJeb descent.
PHOEBE_ASCENT_ALT_KM = 20.0  # Asymmetric floor below Athena 2's 45 km park (Orion 1 Lesson 2).
PLANE_ALIGN_MAX_DEG = 1.5
IMPACT_PE_KM = -5.0

SURFACE_EXPS = (MATERIALS, GOO, GRAVIOLI, SEISMOMETER, THERMOMETER, BAROMETER, CREW_REPORT)
REPEATABLE_SURFACE_EXPS = (GRAVIOLI, SEISMOMETER, THERMOMETER, BAROMETER, CREW_REPORT)


def _descent_stage_margin(
    craft,
    *,
    min_lf: float = HOP_MIN_LF,
    min_dv: float = HOP_MIN_DV_MS,
) -> tuple[bool, float, float, str]:
    """Verify Terrier active/fueled, Descent-tank LF (excluding Ascent tank), and Terrier-only KER dV."""
    v = craft.vessel
    terriers = [e for e in v.parts.engines if e.part.name == "liquidEngine3.v2"]
    if not terriers:
        return False, 0.0, 0.0, "Descent Stage Terrier already separated"
    terrier = terriers[0]
    if not terrier.active or not terrier.has_fuel:
        return False, 0.0, 0.0, f"Terrier not ready (active={terrier.active}, has_fuel={terrier.has_fuel})"

    descent_lf = sum(float(p.resources.amount("LiquidFuel")) for p in v.parts.all if p.name in DESCENT_TANK_NAMES)

    # Match Terrier's own KER stage strictly (never fall back to Spark's stage dV).
    spark_stages = {e.part.stage for e in v.parts.engines if e.part.name == "liquidEngineMini.v2"}
    sparks_active = any(e.active for e in v.parts.engines if e.part.name == "liquidEngineMini.v2")
    terrier_dv = 0.0
    try:
        ker = getattr(craft.ctx.conn, "kerbal_engineer_redux", None)
        if ker is not None and ker.available:
            stages = list(ker.stages(v))
            t_stage = terrier.part.stage
            if t_stage not in spark_stages:
                for s in stages:
                    if s.number == t_stage and float(s.delta_v) > 0.0:
                        terrier_dv = float(s.delta_v)
                        break
            if terrier_dv <= 0.0 and not sparks_active:
                cur = v.control.current_stage
                if cur not in spark_stages:
                    for s in stages:
                        if s.number == cur and float(s.delta_v) > 0.0:
                            terrier_dv = float(s.delta_v)
                            break
            if terrier_dv <= 0.0 and spark_stages:
                hi_spark = max(spark_stages)
                for s in sorted(stages, key=lambda st: st.number, reverse=True):
                    if s.number > hi_spark and float(s.delta_v) > 0.0:
                        terrier_dv = float(s.delta_v)
                        break
    except Exception as exc:
        log.warning("Terrier KER stage lookup failed (%s); treating Terrier dV as 0 m/s.", exc)

    ok = descent_lf >= min_lf and terrier_dv >= min_dv
    detail = f"Descent LF {descent_lf:.1f} (min {min_lf:.0f}) | Terrier KER dV {terrier_dv:.0f} m/s (min {min_dv:.0f})"
    return ok, descent_lf, terrier_dv, detail


def _land_on_biome(
    ctx,
    craft,
    *,
    biome: str,
    exclude_biomes: tuple[str, ...],
    search_lats: tuple[float, ...],
    max_slope_deg: float,
    screenshot_label: str,
    align_in_plane: bool = True,
    fallbacks: tuple[tuple[str, tuple[str, ...], tuple[float, ...], float], ...] = (),
) -> None:
    """Pick a flat site in `biome`, warp to an in-plane (<= 12 deg) sunlit window, and land autonomously."""
    candidates = ((biome, exclude_biomes, search_lats, max_slope_deg),) + fallbacks
    lat_lon: tuple[float, float] | None = None
    picked_biome = biome

    for cand_biome, cand_excl, cand_lats, cand_slope in candidates:
        for max_lat in cand_lats:
            try:
                lat_lon = pick_flat_site(
                    ctx,
                    biome=cand_biome,
                    exclude_biomes=cand_excl,
                    prefer_parent_facing=False,
                    daylight="prefer",
                    max_slope_deg=cand_slope,
                    max_lat=max_lat,
                )
                picked_biome = cand_biome
                break
            except RuntimeError:
                continue
        if lat_lon is not None:
            if picked_biome != biome:
                log.warning("No flat '%s' site found within bounds — falling back to '%s'.", biome, picked_biome)
            break

    if lat_lon is None:
        craft.hand_over(f"Could not locate flat landing site for '{biome}' (or fallbacks) — land manually.")
        return

    lat, lon = lat_lon

    def _dot(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
        return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]

    def _cross(a: tuple[float, float, float], b: tuple[float, float, float]) -> tuple[float, float, float]:
        return (
            a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0],
        )

    def _norm(vec: tuple[float, float, float]) -> tuple[float, float, float]:
        mag = math.sqrt(_dot(vec, vec))
        return (0.0, 0.0, 0.0) if mag < 1e-12 else (vec[0] / mag, vec[1] / mag, vec[2] / mag)

    body = ctx.vessel.orbit.body
    srf = body.reference_frame
    non_rot = body.non_rotating_reference_frame
    rot_period = body.rotational_period
    omega = (2.0 * math.pi) / rot_period

    sun = ctx.sc.bodies["Sun"]
    sp = sun.position(srf)
    s_lat = body.latitude_at_position(sp, srf)
    s_lon = body.longitude_at_position(sp, srf)
    lat_r = math.radians(lat)
    s_lat_r = math.radians(s_lat)
    max_zenith_deg = min(88.0, max(65.0, abs(lat) + 8.0))

    def _zenith_at(dt_s: float) -> float:
        s_lon_dt = s_lon - (360.0 * dt_s / rot_period)
        sin_e = max(
            -1.0,
            min(
                1.0,
                math.sin(lat_r) * math.sin(s_lat_r)
                + math.cos(lat_r) * math.cos(s_lat_r) * math.cos(math.radians(lon - s_lon_dt)),
            ),
        )
        return math.degrees(math.acos(sin_e))

    # Build inertial rotation basis for landing site (lat, lon) relative to our current polar orbital plane.
    h_hat = _norm(_cross(ctx.vessel.position(non_rot), ctx.vessel.velocity(non_rot)))
    p_here = body.surface_position(lat, lon, non_rot)
    r_site = _norm(p_here)
    k_hat = _norm(body.surface_position(90.0, 0.0, non_rot))
    r_z = _dot(r_site, k_hat)
    r_eq = (r_site[0] - r_z * k_hat[0], r_site[1] - r_z * k_hat[1], r_site[2] - r_z * k_hat[2])
    rho = math.sqrt(_dot(r_eq, r_eq))
    e1 = (r_eq[0] / rho, r_eq[1] / rho, r_eq[2] / rho) if rho >= 1e-4 else (1.0, 0.0, 0.0)
    p_east = body.surface_position(lat, lon + 1.0, non_rot)
    d_east = (p_east[0] - p_here[0], p_east[1] - p_here[1], p_east[2] - p_here[2])
    dk = _dot(d_east, k_hat)
    de1 = _dot(d_east, e1)
    e2 = _norm(
        (
            d_east[0] - dk * k_hat[0] - de1 * e1[0],
            d_east[1] - dk * k_hat[1] - de1 * e1[1],
            d_east[2] - dk * k_hat[2] - de1 * e1[2],
        )
    )

    def _plane_err_at(dt_s: float) -> float:
        if not align_in_plane or rho < 1e-4:
            return 0.0
        ang = omega * dt_s
        c = math.cos(ang)
        s = math.sin(ang)
        r_dt = (
            r_z * k_hat[0] + rho * (c * e1[0] + s * e2[0]),
            r_z * k_hat[1] + rho * (c * e1[1] + s * e2[1]),
            r_z * k_hat[2] + rho * (c * e1[2] + s * e2[2]),
        )
        return math.degrees(math.asin(min(1.0, abs(_dot(r_dt, h_hat)))))

    err_now = _plane_err_at(0.0)
    zen_now = _zenith_at(0.0)
    if err_now <= LAND_IN_PLANE_MAX_DEG and zen_now <= max_zenith_deg:
        log.info(
            "Target '%s' (lat=%+.1f, lon=%+.1f) is in-plane (%.1f deg <= %.0f deg) and sunlit (zenith %.1f deg).",
            picked_biome,
            lat,
            lon,
            err_now,
            LAND_IN_PLANE_MAX_DEG,
            zen_now,
        )
    else:
        # 1) Prefer earliest window (<= 1 rotation) that is BOTH in-plane (<= 12 deg) and sunlit (zenith <= max_zenith).
        # 2) If terminator orbit leaves no bright crossing, relax daylight to zenith <= 82 deg while staying in-plane.
        # 3) Otherwise take earliest pure in-plane crossing (<= 5.6 h) so MechJeb never wastes ~200 m/s out-of-plane.
        best_dt: int | None = None
        best_reason = ""
        for z_lim, scan_frac, tag in (
            (max_zenith_deg, 1.0, "in-plane + sunlit"),
            (82.0, 1.0, "in-plane + low-sun"),
            (180.0, 0.55, "in-plane (night/lights)"),
        ):
            cand_dt: int | None = None
            cand_err = 999.0
            for dt in range(0, int(scan_frac * rot_period) + 1, 60):
                p_err = _plane_err_at(float(dt))
                z_deg = _zenith_at(float(dt))
                if p_err <= LAND_IN_PLANE_MAX_DEG and z_deg <= z_lim:
                    if p_err < cand_err:
                        cand_err = p_err
                        cand_dt = dt
                    elif cand_dt is not None and p_err > cand_err:
                        break
            if cand_dt is not None:
                best_dt = cand_dt
                best_reason = tag
                break

        if best_dt is not None and best_dt > 20:
            log.info(
                "Warping %.1f min in orbit for '%s' %s window (plane %.1f -> %.1f deg, zenith %.1f -> %.1f deg).",
                best_dt / 60.0,
                picked_biome,
                best_reason,
                err_now,
                _plane_err_at(float(best_dt)),
                zen_now,
                _zenith_at(float(best_dt)),
            )
            warp_to(ctx, ctx.sc.ut + best_dt, lead_s=15.0, label=f"Minmus {picked_biome} {best_reason}")

    craft.require(
        craft.land(lat=lat, lon=lon, touchdown_speed=0.5, use_rcs=False),
        f"Phoebe 2 crewed Minmus {picked_biome} landing",
    )
    craft.screenshot(screenshot_label)
    _, lf_rem, dv_rem, _ = _descent_stage_margin(craft, min_lf=0.0, min_dv=0.0)
    log.info(
        "Phoebe 2 landed upright on Minmus (%s) | Descent LF %.1f | Terrier KER dV %.0f m/s.",
        craft.vessel.biome,
        lf_rem,
        dv_rem,
    )


def _collect_dual_surface_science(craft) -> list[str]:
    """Collect two Minmus surface science stacks into 2x ScienceBox; return any leftover sensor titles."""

    def _trigger_box(part) -> bool:
        for mod in part.modules:
            if mod.name != "ModuleScienceContainer":
                continue
            for act in mod.action_list:
                if "collect" in act.gui_name.lower() or "collect" in act.name.lower():
                    try:
                        act.activated = True
                        time.sleep(0.4)
                        return True
                    except Exception as exc:
                        log.warning("CollectAllAction failed on %s: %s", part.title, exc)
            for ev in mod.event_list:
                if "collect" in ev.gui_name.lower() or "collect" in ev.name.lower():
                    try:
                        ev.trigger()
                        time.sleep(0.4)
                        return True
                    except Exception as exc:
                        log.warning("CollectAllEvent failed on %s: %s", part.title, exc)
        return False

    def _box_counts(boxes: list) -> str:
        out = []
        for idx, box in enumerate(boxes, start=1):
            val = "?"
            for mod in box.modules:
                if mod.name == "ModuleScienceContainer":
                    for fld in mod.field_list:
                        if "data" in fld.gui_name.lower() or "stored" in fld.gui_name.lower():
                            val = str(fld.value)
                            break
            out.append(f"Phoebe-ESU#{idx}={val}")
        return " | ".join(out)

    def _matches(exp, names: tuple[str, ...]) -> bool:
        return any(t.lower() in exp.name.lower() or t.lower() in exp.title.lower() for t in names)

    boxes = [p for p in craft.vessel.parts.all if p.name == "ScienceBox"]
    if len(boxes) < 2:
        log.warning("Expected 2x ScienceBox on Phoebe 2 (found %d); collecting single stack.", len(boxes))

    # Pre-pass hygiene for multi-biome hops: pull any leftover sensor data into ScienceBox(es) first;
    # any repeatable sensor STILL holding data after CollectAll is guaranteed already duplicated in both
    # ScienceBoxes, so dumping it clears the sensor for the new biome without losing unique science.
    stale_repeatables = [
        e for e in craft.vessel.parts.experiments
        if _matches(e, REPEATABLE_SURFACE_EXPS) and e.has_data and not e.inoperable
    ]
    if stale_repeatables:
        if boxes:
            for box in boxes:
                _trigger_box(box)
            for exp in craft.vessel.parts.experiments:
                if _matches(exp, REPEATABLE_SURFACE_EXPS) and exp.has_data and not exp.inoperable:
                    try:
                        log.info("Clearing already-duplicated stale data from %s before new biome pass.", exp.title)
                        exp.dump()
                    except Exception as exc:
                        log.warning("Could not clear stale sensor %s (%s).", exp.title, exc)
        else:
            log.warning(
                "No ScienceBox found — leaving %d sensor(s) with existing data untouched to avoid data loss.",
                len(stale_repeatables),
            )

    # Pass 1: SC-9001R #1 + Goo #1 + reusable GRAVMAX/Seismic/Thermometer/Barometer/CrewReport -> ScienceBox #1.
    craft.do_science(experiments=SURFACE_EXPS, on_data=KEEP, force=True, one_per_type=True)
    if boxes:
        _trigger_box(boxes[0])

    # Pass 2: fresh SC-9001R #2 + Goo #2 + reusable instruments -> ScienceBox #2.
    # Re-triggering ScienceBox #1 handles KSP's quirk where CollectAll on ESU #2 pulls from ESU #1 first.
    if len(boxes) >= 2:
        craft.do_science(experiments=SURFACE_EXPS, on_data=KEEP, force=True, one_per_type=True)
        _trigger_box(boxes[1])
        _trigger_box(boxes[0])

    # Audit leftover Copy #2 sitting on sensors (KSP multi-biome ScienceBox ping-pong) so Bob can collect on EVA.
    leftover: list[str] = []
    for exp in craft.vessel.parts.experiments:
        if _matches(exp, SURFACE_EXPS) and exp.has_data:
            leftover.append(exp.title)

    if leftover:
        log.warning(
            "Uncollected Copy #2 still on sensor(s) at %s: %s — have Bob EVA Take Data -> Store in Phoebe-ESU#2.",
            craft.vessel.biome,
            ", ".join(leftover),
        )
    log.info("Dual-copy Minmus surface science collected on %s (%s).", craft.vessel.biome, _box_counts(boxes))
    return leftover


with Mission("Orion 2 Phoebe") as mission:
    craft = mission.craft()
    ctx = mission.ctx
    assert ctx is not None

    if mission.step("prepare_descent"):
        craft.require_vessel(part_name="mk2LanderCabin.v2", min_crew=2)
        if craft.vessel.parts.with_name("command-25-1"):
            craft.abort("Phoebe 2 is still docked to Athena 2 — undock via PAW and switch focus to Phoebe 2 first.")

        cabins = craft.vessel.parts.with_name("mk2LanderCabin.v2")
        craft.vessel.parts.controlling = cabins[0]
        craft.deploy_payload(open_bays=False)
        for eng in craft.vessel.parts.engines:
            if eng.part.name == "liquidEngineMini.v2" and eng.active:
                eng.active = False
        craft.activate_engines(part_name="liquidEngine3.v2")
        crew_names = ", ".join(c.name for c in craft.vessel.crew)
        _, lf_rem, dv_rem, _ = _descent_stage_margin(craft, min_lf=0.0, min_dv=0.0)
        log.info(
            "Phoebe 2 Descent Stage armed with crew (%s) | Descent LF %.1f | Terrier KER dV %.0f m/s.",
            crew_names,
            lf_rem,
            dv_rem,
        )

    if mission.step("land_minmus"):
        craft.require_vessel(part_name="mk2LanderCabin.v2", min_crew=2)
        if craft.vessel.parts.with_name("command-25-1"):
            craft.abort("Phoebe 2 is still docked to Athena 2 — undock before landing.")
        if craft.body_name != "Minmus":
            craft.abort(f"Expected Minmus SOI for landing, currently at {craft.body_name}.")

        cabins = craft.vessel.parts.with_name("mk2LanderCabin.v2")
        craft.vessel.parts.controlling = cabins[0]
        craft.deploy_payload(open_bays=False)
        for eng in craft.vessel.parts.engines:
            if eng.part.name == "liquidEngineMini.v2" and eng.active:
                eng.active = False
        craft.activate_engines(part_name="liquidEngine3.v2")

        # Site #1: strict untouched 'Flats' lakebed (excluding Great/Greater/Lesser Flats).
        _land_on_biome(
            ctx,
            craft,
            biome="Flats",
            exclude_biomes=("Great Flats", "Greater Flats", "Lesser Flats"),
            search_lats=(12.0, 25.0, 35.0),
            max_slope_deg=2.0,
            screenshot_label="phoebe_2_flats_landed",
            align_in_plane=True,
            fallbacks=(("Greater Flats", ("Great Flats", "Lesser Flats"), (12.0, 25.0), 2.0),),
        )

    if mission.step("surface_science_and_eva"):
        craft.require_vessel(part_name="mk2LanderCabin.v2", min_crew=2)
        leftover = _collect_dual_surface_science(craft)
        _, lf_rem, dv_rem, _ = _descent_stage_margin(craft, min_lf=0.0, min_dv=0.0)
        leftover_note = (
            f"  * UNCOLLECTED COPY #2 ON SENSORS ({', '.join(leftover)}): Bob EVA Take Data -> Store in Phoebe-ESU#2!\n"
            if leftover
            else ""
        )

        if not mission.dry_run:
            mission.disarm_all()
            mission.wait_for_player(
                f"Site #1: Phoebe 2 landed on Minmus ({craft.vessel.biome}) — dual instrument science collected.\n"
                f"Descent margin: {lf_rem:.1f} LF (gate >= {HOP_MIN_LF:.0f}) | "
                f"Terrier KER {dv_rem:.0f} m/s (gate >= {HOP_MIN_DV_MS:.0f}).\n"
                "Crewed Bob + Bill EVA operations:\n"
                f"{leftover_note}"
                "  1. EVA Bob (Scientist): collect Surface Sample (x2 -> store in Phoebe-ESU#1 & #2 / Cabin),\n"
                "     EVA Report, EVA Science (if EVA Experiments Kit packed), plant Orion 2 Flag, and\n"
                "     RESET used SC-9001R + Mystery Goo canisters for hops.\n"
                "  2. Breaking Ground (from Descent Stage SEQ-24 Cargo Storage Unit): deploy Control Station,\n"
                "     HG-48 antenna, 2x OX-Stat-PD solar (Bill for Engineer power bonus), Go-ob ED Monitor,\n"
                "     and Grand Slam Passive Seismometer (Bob for Scientist boost).\n"
                "  3. Board BOTH Bob and Bill back inside Phoebe 2 Mk2 Lander Can, retract ladders, and\n"
                "     confirm Explore Minmus (Crew) -> Land on Minmus ticked green.\n"
                "  4. Press Continue for gated Hop #1 to Greater Flats (or final ascent if below margin)."
            )

        craft.require_vessel(part_name="mk2LanderCabin.v2", min_crew=2)
        craft.screenshot("phoebe_2_flats_pre_hop")

    if mission.step("hop_1_greater_flats"):
        craft.require_vessel(part_name="mk2LanderCabin.v2", min_crew=2)
        if craft.body_name != "Minmus":
            craft.abort(f"Expected Minmus SOI for Hop #1, currently at {craft.body_name}.")

        cabins = craft.vessel.parts.with_name("mk2LanderCabin.v2")
        craft.vessel.parts.controlling = cabins[0]
        for eng in craft.vessel.parts.engines:
            if eng.part.name == "liquidEngineMini.v2" and eng.active:
                eng.active = False
        craft.activate_engines(part_name="liquidEngine3.v2")

        hop_ok, _, _, margin_msg = _descent_stage_margin(craft, min_lf=HOP_MIN_LF, min_dv=HOP_MIN_DV_MS)
        if craft.vessel.situation.name == "landed" and not hop_ok:
            log.info("Hop #1 (Greater Flats) skipped — %s. Proceeding to ascent_liftoff.", margin_msg)
        else:
            if craft.vessel.situation.name == "landed":
                log.info(
                    "Hop #1 GO (%s) — hopping to %.0f km polar orbit for Greater Flats.",
                    margin_msg,
                    HOP_ORBIT_ALT_KM,
                )
                craft.require(
                    craft.liftoff_to_orbit(alt_km=HOP_ORBIT_ALT_KM, heading_deg=HOP_POLAR_HEADING_DEG),
                    "Hop #1 Descent-Stage liftoff to 15 km polar orbit",
                )

            land_ok, _, _, land_msg = _descent_stage_margin(craft, min_lf=HOP_LAND_MIN_LF, min_dv=HOP_LAND_MIN_DV_MS)
            if not land_ok:
                craft.hand_over(
                    f"Hop #1 descent margin below floor ({land_msg}) — abort landing and stage Ascent Stage for LOR."
                )

            # Site #2: strict 'Greater Flats' (exclude Great/Lesser Flats; never put 'Flats' in exclude_biomes).
            _land_on_biome(
                ctx,
                craft,
                biome="Greater Flats",
                exclude_biomes=("Great Flats", "Lesser Flats"),
                search_lats=(12.0, 25.0),
                max_slope_deg=2.0,
                screenshot_label="phoebe_2_greater_flats_landed",
                align_in_plane=True,
                fallbacks=(("Midlands", ("Flats",), (15.0, 30.0, 45.0, 55.0), 5.0),),
            )
            leftover = _collect_dual_surface_science(craft)
            _, lf_rem, dv_rem, _ = _descent_stage_margin(craft, min_lf=0.0, min_dv=0.0)
            leftover_note = (
                f"  * UNCOLLECTED COPY #2 ON SENSORS ({', '.join(leftover)}): Bob EVA Take Data -> Store in Phoebe-ESU#2!\n"
                if leftover
                else ""
            )

            if not mission.dry_run:
                mission.disarm_all()
                mission.wait_for_player(
                    f"Site #2 (Hop #1): Phoebe 2 landed on Minmus ({craft.vessel.biome}) — dual science collected.\n"
                    f"Descent margin: {lf_rem:.1f} LF (gate >= {HOP_MIN_LF:.0f}) | "
                    f"Terrier KER {dv_rem:.0f} m/s (gate >= {HOP_MIN_DV_MS:.0f}).\n"
                    "Crewed Bob + Bill EVA operations:\n"
                    f"{leftover_note}"
                    "  1. EVA Bob (Scientist): collect Surface Sample (x2 -> store in Phoebe-ESU#1 & #2 / Cabin),\n"
                    "     EVA Report, EVA Science (if kit packed), optional Flag, and RESET SC-9001R + Mystery Goo.\n"
                    "  2. Board BOTH Bob and Bill back inside Phoebe 2 Mk2 Lander Can and retract ladders.\n"
                    "  3. Press Continue for gated Hop #2 to Midlands (or final ascent if below margin)."
                )
            craft.require_vessel(part_name="mk2LanderCabin.v2", min_crew=2)

    if mission.step("hop_2_midlands"):
        craft.require_vessel(part_name="mk2LanderCabin.v2", min_crew=2)
        if craft.body_name != "Minmus":
            craft.abort(f"Expected Minmus SOI for Hop #2, currently at {craft.body_name}.")

        cabins = craft.vessel.parts.with_name("mk2LanderCabin.v2")
        craft.vessel.parts.controlling = cabins[0]
        for eng in craft.vessel.parts.engines:
            if eng.part.name == "liquidEngineMini.v2" and eng.active:
                eng.active = False
        craft.activate_engines(part_name="liquidEngine3.v2")

        hop_ok, _, _, margin_msg = _descent_stage_margin(craft, min_lf=HOP_MIN_LF, min_dv=HOP_MIN_DV_MS)
        if craft.vessel.situation.name == "landed" and not hop_ok:
            log.info("Hop #2 (Midlands) skipped — %s. Proceeding to ascent_liftoff.", margin_msg)
        else:
            if craft.vessel.situation.name == "landed":
                log.info(
                    "Hop #2 GO (%s) — hopping to %.0f km polar orbit for Midlands (|lat| <= 55 deg).",
                    margin_msg,
                    HOP_ORBIT_ALT_KM,
                )
                craft.require(
                    craft.liftoff_to_orbit(alt_km=HOP_ORBIT_ALT_KM, heading_deg=HOP_POLAR_HEADING_DEG),
                    "Hop #2 Descent-Stage liftoff to 15 km polar orbit",
                )

            land_ok, _, _, land_msg = _descent_stage_margin(craft, min_lf=HOP_LAND_MIN_LF, min_dv=HOP_LAND_MIN_DV_MS)
            if not land_ok:
                craft.hand_over(
                    f"Hop #2 descent margin below floor ({land_msg}) — abort landing and stage Ascent Stage for LOR."
                )

            # Site #3: untouched 'Midlands' (fallback 'Lowlands') strictly within |lat| <= 55.0 deg so
            # Iris-Minmus 1/2/3 (400 km eq, ~73 deg terrain relay ceiling) guarantees 24/7 CommNet lock.
            _land_on_biome(
                ctx,
                craft,
                biome="Midlands",
                exclude_biomes=("Flats",),
                search_lats=(15.0, 30.0, 45.0, 55.0),
                max_slope_deg=5.0,
                screenshot_label="phoebe_2_midlands_landed",
                align_in_plane=True,
                fallbacks=(("Lowlands", ("Flats",), (15.0, 30.0, 45.0, 55.0), 5.0),),
            )
            leftover = _collect_dual_surface_science(craft)
            leftover_note = (
                f"  * UNCOLLECTED COPY #2 ON SENSORS ({', '.join(leftover)}): Bob EVA Take Data -> Store in Phoebe-ESU#2!\n"
                if leftover
                else ""
            )

            if not mission.dry_run:
                mission.disarm_all()
                mission.wait_for_player(
                    f"Site #3 (Hop #2): Phoebe 2 landed on Minmus ({craft.vessel.biome}) — dual science collected.\n"
                    "Final surface Bob + Bill EVA operations before Ascent Stage liftoff:\n"
                    f"{leftover_note}"
                    "  1. EVA Bob (Scientist): collect Surface Sample (x2 -> store in Phoebe-ESU#1 & #2 / Cabin),\n"
                    "     EVA Report, EVA Science (if kit packed), and optional Flag.\n"
                    "  2. Board BOTH Bob and Bill back inside Phoebe 2 Mk2 Lander Can and retract ladders.\n"
                    "  3. Press Continue to wait for zero-plane-change window, verify CommNet, stage EP-18, and launch."
                )
            craft.require_vessel(part_name="mk2LanderCabin.v2", min_crew=2)

    if mission.step("ascent_liftoff"):
        craft.require_vessel(part_name="mk2LanderCabin.v2", min_crew=2)
        if craft.body_name != "Minmus":
            craft.abort(f"Expected Minmus surface for ascent liftoff, currently at {craft.body_name}.")

        def _dot(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
            return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]

        def _cross(a: tuple[float, float, float], b: tuple[float, float, float]) -> tuple[float, float, float]:
            return (
                a[1] * b[2] - a[2] * b[1],
                a[2] * b[0] - a[0] * b[2],
                a[0] * b[1] - a[1] * b[0],
            )

        def _norm(vec: tuple[float, float, float]) -> tuple[float, float, float]:
            mag = math.sqrt(_dot(vec, vec))
            return (0.0, 0.0, 0.0) if mag < 1e-12 else (vec[0] / mag, vec[1] / mag, vec[2] / mag)

        def _align_and_tangent_heading() -> float:
            try:
                target = find_vessel_in_soi(ctx, ORION_QUERY, body_name="Minmus")
            except RuntimeError as exc:
                log.warning("Could not find '%s' in Minmus SOI (%s) — defaulting heading to 5.0 deg.", ORION_QUERY, exc)
                return 5.0

            body = ctx.vessel.orbit.body
            non_rot = body.non_rotating_reference_frame
            srf = body.reference_frame
            inc_deg = math.degrees(target.orbit.inclination)
            eff_inc = min(inc_deg, 180.0 - inc_deg)
            h_hat = _norm(_cross(target.position(non_rot), target.velocity(non_rot)))

            if ctx.vessel.situation.name == "landed":
                fl = ctx.vessel.flight(srf)
                lat, lon = fl.latitude, fl.longitude
                effective_max_err = max(PLANE_ALIGN_MAX_DEG, max(0.0, abs(lat) - eff_inc) + 1.0)
                r_hat = _norm(ctx.vessel.position(non_rot))
                err_now = math.degrees(math.asin(min(1.0, abs(_dot(r_hat, h_hat)))))
                if err_now <= effective_max_err:
                    log.info(
                        "Landing site aligned with '%s' orbital plane (%.2f deg <= %.1f deg).",
                        target.name,
                        err_now,
                        effective_max_err,
                    )
                else:
                    k_hat = _norm(body.surface_position(90.0, 0.0, non_rot))
                    r_z = _dot(r_hat, k_hat)
                    r_eq = (r_hat[0] - r_z * k_hat[0], r_hat[1] - r_z * k_hat[1], r_hat[2] - r_z * k_hat[2])
                    rho = math.sqrt(_dot(r_eq, r_eq))
                    if rho >= 1e-4:
                        e1 = (r_eq[0] / rho, r_eq[1] / rho, r_eq[2] / rho)
                        p_here = body.surface_position(lat, lon, non_rot)
                        p_east = body.surface_position(lat, lon + 1.0, non_rot)
                        d_east = (p_east[0] - p_here[0], p_east[1] - p_here[1], p_east[2] - p_here[2])
                        dk = _dot(d_east, k_hat)
                        de1 = _dot(d_east, e1)
                        e2 = _norm(
                            (
                                d_east[0] - dk * k_hat[0] - de1 * e1[0],
                                d_east[1] - dk * k_hat[1] - de1 * e1[1],
                                d_east[2] - dk * k_hat[2] - de1 * e1[2],
                            )
                        )
                        rot_period = body.rotational_period
                        omega = (2.0 * math.pi) / rot_period
                        best_dt = 0
                        best_err = err_now
                        for dt in range(30, int(rot_period) + 1, 30):
                            ang = omega * dt
                            c = math.cos(ang)
                            s = math.sin(ang)
                            r_dt = (
                                r_z * k_hat[0] + rho * (c * e1[0] + s * e2[0]),
                                r_z * k_hat[1] + rho * (c * e1[1] + s * e2[1]),
                                r_z * k_hat[2] + rho * (c * e1[2] + s * e2[2]),
                            )
                            err_dt = math.degrees(math.asin(min(1.0, abs(_dot(r_dt, h_hat)))))
                            if err_dt < best_err:
                                best_err = err_dt
                                best_dt = dt
                            elif best_err <= effective_max_err and err_dt > best_err:
                                break
                        if best_dt > 20:
                            log.info(
                                "Waiting on surface for zero-plane-change window under '%s': %.2f -> ~%.2f deg in %.1f min.",
                                target.name,
                                err_now,
                                best_err,
                                best_dt / 60.0,
                            )
                            warp_to(ctx, ctx.sc.ut + best_dt, lead_s=10.0, label="Minmus zero-plane-change window")
                            r_after = _norm(ctx.vessel.position(non_rot))
                            err_after = math.degrees(math.asin(min(1.0, abs(_dot(r_after, h_hat)))))
                            log.info("Surface launch window reached: plane offset %.2f -> %.2f deg.", err_now, err_after)

            # Exact orbital tangent t_hat = cross(h_hat, r_hat) projected onto local (east_hat, north_hat).
            fl = ctx.vessel.flight(srf)
            lat, lon = fl.latitude, fl.longitude
            r_hat = _norm(ctx.vessel.position(non_rot))
            t_hat = _norm(_cross(h_hat, r_hat))
            p_here = body.surface_position(lat, lon, non_rot)
            p_east = body.surface_position(lat, lon + 0.5, non_rot)
            d_e = (p_east[0] - p_here[0], p_east[1] - p_here[1], p_east[2] - p_here[2])
            er = _dot(d_e, r_hat)
            east_hat = _norm((d_e[0] - er * r_hat[0], d_e[1] - er * r_hat[1], d_e[2] - er * r_hat[2]))
            if lat <= 89.0:
                p_n = body.surface_position(lat + 0.5, lon, non_rot)
                d_n = (p_n[0] - p_here[0], p_n[1] - p_here[1], p_n[2] - p_here[2])
            else:
                p_s = body.surface_position(lat - 0.5, lon, non_rot)
                d_n = (p_here[0] - p_s[0], p_here[1] - p_s[1], p_here[2] - p_s[2])
            nr = _dot(d_n, r_hat)
            ne = _dot(d_n, east_hat)
            north_hat = _norm(
                (
                    d_n[0] - nr * r_hat[0] - ne * east_hat[0],
                    d_n[1] - nr * r_hat[1] - ne * east_hat[1],
                    d_n[2] - nr * r_hat[2] - ne * east_hat[2],
                )
            )
            heading = math.degrees(math.atan2(_dot(t_hat, east_hat), _dot(t_hat, north_hat))) % 360.0
            log.info(
                "Target '%s' inc=%.1f deg at lat=%+.1f deg -> exact tangent liftoff heading %.1f deg.",
                target.name,
                inc_deg,
                lat,
                heading,
            )
            return heading

        heading_deg = _align_and_tangent_heading()

        # Blocker 3 fix: verify live CommNet strictly BEFORE decoupling EP-18 (never jettison landing legs in blackout).
        t_comms = time.monotonic()
        ctx.wait_for_comms()
        comms_wait_s = time.monotonic() - t_comms
        if comms_wait_s > 30.0:
            log.info("CommNet wait elapsed %.0f s — recomputing launch window & tangent heading before EP-18 sep.", comms_wait_s)
            heading_deg = _align_and_tangent_heading()

        # Control-before-decouple (Rule 4): lock Mk2 Lander Can on the retained Ascent Stage before EP-18 sep.
        cabins = craft.vessel.parts.with_name("mk2LanderCabin.v2")
        craft.vessel.parts.controlling = cabins[0]
        craft.vessel.control.throttle = 0.0

        for eng in craft.vessel.parts.engines:
            if eng.part.name == "liquidEngine3.v2" and eng.active:
                eng.active = False

        # Explicit EP-18 decouple by part name (immune to KSP post-undock stage renumbering).
        for ep in craft.vessel.parts.with_name("EnginePlate1p5"):
            if ep.decoupler is not None and not ep.decoupler.decoupled:
                log.info("Separating Phoebe 2 Descent Stage via %s.", ep.title)
                ep.decoupler.decouple()
                time.sleep(0.2)

        # Unconditional post-sep arming (Rule 4): always re-select control point and arm Spark outside guards.
        cabins = craft.vessel.parts.with_name("mk2LanderCabin.v2")
        craft.vessel.parts.controlling = cabins[0]
        craft.activate_engines(part_name="liquidEngineMini.v2")
        log.info("Phoebe 2 Ascent Stage armed (Spark %.0f m/s dV).", craft.stage_dv_ms)

        # Orion 1 Lesson 2: launch into 20 km orbit (asymmetric below Athena 2's 45 km park for upward phasing).
        craft.require(
            craft.liftoff_to_orbit(alt_km=PHOEBE_ASCENT_ALT_KM, heading_deg=heading_deg),
            f"Phoebe 2 polar Minmus liftoff to {PHOEBE_ASCENT_ALT_KM:.0f} km orbit",
        )
        log.info(
            "Phoebe 2 Ascent Stage in %.1f x %.1f km Minmus orbit (%.0f m/s dV rem).",
            craft.vessel.orbit.apoapsis_altitude / 1000.0,
            craft.vessel.orbit.periapsis_altitude / 1000.0,
            craft.stage_dv_ms,
        )

    if mission.step("lor_dock"):
        craft.require_vessel(part_name="mk2LanderCabin.v2", min_crew=2)
        if craft.body_name != "Minmus":
            craft.abort(f"Expected Minmus orbit for LOR docking, currently at {craft.body_name}.")

        cabins = craft.vessel.parts.with_name("mk2LanderCabin.v2")
        craft.vessel.parts.controlling = cabins[0]
        craft.activate_engines(part_name="liquidEngineMini.v2")

        # Upward phasing from 20 km -> 45 km keeps periapsis well clear of Minmus's 5.7 km peaks.
        craft.require(
            craft.rendezvous(ORION_QUERY, body="Minmus", distance_m=50.0),
            "Minmus LOR rendezvous with Orion 2 (20 km -> 45 km)",
        )
        craft.require(
            craft.dock_with(ORION_QUERY, body="Minmus", speed_limit=0.35),
            "Minmus LOR hard-dock Phoebe 2 with Orion 2",
        )
        time.sleep(2.0)
        craft.screenshot("phoebe_2_minmus_lor_dock")

        if not mission.dry_run:
            mission.disarm_all()
            mission.wait_for_player(
                "Phoebe 2 Ascent Stage hard-docked to Orion 2 in 45 km polar Minmus orbit:\n"
                "  1. CREW TRANSFER: Move Bob and Bill from Phoebe 2 Mk2 Lander Can BACK into Athena 2\n"
                "     Pandora pod. VERIFY 0 CREW REMAIN IN PHOEBE 2!\n"
                "  2. SCIENCE TRANSFER: Trigger 'Collect All' on Athena 2's ScienceBox #1 and #2 (or transfer\n"
                "     all multi-biome surface science, Surface Samples & Crew Reports from Phoebe 2 into\n"
                "     Athena 2's 2x ScienceBox above HeatShield2).\n"
                "  3. ZERO-DATA CHECK: Verify Phoebe-ESU#1, Phoebe-ESU#2, AND Phoebe 2 Mk2 Lander Can ALL\n"
                "     show 0 stored data before undocking (so zero samples are lost on impact!).\n"
                "  4. Undock EMPTY Phoebe 2 Ascent Stage via PAW, switch focus to Phoebe 2 ('[' / ']'), and\n"
                "     back 30-50 m clear of Orion 2 on RCS.\n"
                "  5. Press Continue to burn EMPTY Phoebe 2 Ascent Stage onto a zero-debris Minmus impact (Pe -5 km)."
            )

    if mission.step("impact_disposal"):
        # CRITICAL HARDCORE GUARD: strictly max_crew=0 so Bob or Bill can never be deorbited in Phoebe 2!
        craft.require_vessel(part_name="mk2LanderCabin.v2", max_crew=0)
        if craft.vessel.parts.with_name("command-25-1"):
            craft.abort(
                "SAFETY ABORT: Phoebe 2 is still docked to Athena 2 — undock and switch focus to Phoebe 2 first."
            )
        if craft.body_name != "Minmus":
            craft.abort(f"Expected Minmus orbit for impact disposal, currently at {craft.body_name}.")

        cabins = craft.vessel.parts.with_name("mk2LanderCabin.v2")
        craft.vessel.parts.controlling = cabins[0]
        craft.activate_engines(part_name="liquidEngineMini.v2")

        if craft.vessel.orbit.periapsis_altitude >= 0.0:
            craft.require(
                craft.change_periapsis(IMPACT_PE_KM, at="x_from_now", lead_time=30.0),
                "Phoebe 2 Ascent Stage Minmus impact burn",
            )

        pe_km = craft.vessel.orbit.periapsis_altitude / 1000.0
        if pe_km >= 0.0:
            craft.hand_over(f"Expected negative Minmus Pe on Phoebe 2 Ascent Stage, got {pe_km:.1f} km.")
        else:
            log.info(
                "Empty Phoebe 2 Ascent Stage on clean Minmus impact trajectory (Pe = %.1f km). "
                "Switch focus back to Orion 2 and press Continue in orion_2.py for Minmus return.",
                pe_km,
            )
