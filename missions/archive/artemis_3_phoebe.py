"""Artemis 3 Phoebe — Crewed 4-Biome Mun Hub H4 One-Way Hopper & Upward Mun LOR Docking.

Single-vessel child script run after operator transfers landing crew into Phoebe 3 (mk1-3pod)
and undocks from Athena 2 in ~35 km Mun orbit (one-way SW -> NE chain, 70.5 km total hops):
  1. land_site_1_midland_craters: Verify crewed Phoebe 3 solo (min_crew=1), lock mk1-3pod control,
     deploy solar/antenna, arm ONLY the 2x Descent Terriers (parent == EnginePlate2), live fine-grid
     refine Midland Craters (-15.00, -172.50), wait for morning daylight, land autonomously, collect
     dual-copy surface science into 2x ScienceBox, and pause once for Site 1 EVA (Surface Sample x2,
     Flag, BG kit, Scientist reset of SC-9001 & Mystery Goo).
  2. hop_site_2_midlands: Live fine-grid refinement around Hub H4 Midlands (-10.90, -168.10, 20.7 km
     NE), ZEM/ZEV PDG hop, dual-copy surface science, and single Site 2 EVA (+ conditional Ascent ->
     Descent LFO cross-transfer instructions if needed for Hop #2).
  3. hop_site_3_highlands: Live fine-grid refinement around Highlands (-7.50, -160.00, 30.3 km ENE),
     ZEM/ZEV PDG hop, dual-copy surface science, and single Site 3 EVA (+ conditional Ascent ->
     Descent LFO cross-transfer instructions keeping Ascent >= 1,100 m/s for Hop #3).
  4. hop_site_4_east_farside: Live fine-grid refinement around East Farside Crater (-2.50, -157.50,
     19.5 km NNE), ZEM/ZEV PDG hop, dual-copy surface science, and single Site 4 EVA + reverse
     Descent -> Ascent LFO top-off instructions so zero usable fuel is left behind on the Mun.
  5. fith_ascent: Pre-separation reverse LFO top-off safety guard (protects against skipped final
     hop jettisoning usable fuel), Descent-sensor science audit, zero-plane-change launch window
     under Athena 2, exact orbital tangent heading, lock mk1-3pod control, decouple EnginePlate1p5
     (0.15 s settle), activate Ascent Terrier, and ascend to 20 km Mun orbit (upward LOR phasing).
  6. lor_dock: Guarded plane match with Athena 2 (if rel inc > 0.5 deg), open shielded nose port
     (dockingPort1), upward rendezvous (20 -> 35 km, 90 m standoff), and hard-dock onto Athena 2.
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
    Ok,
    SEISMOMETER,
    THERMOMETER,
    clear_nodes,
    execute_next_node,
    set_smart_ass,
    warp_to,
)
from fsw.hopper import minimum_energy_hop_dv
from fsw.landing import site_relief_m, site_slope_deg
from fsw.log import get_logger

log = get_logger("artemis_3_phoebe")

ASCENT_ORBIT_ALT_KM = 20.0  # Canonical upward Mun LOR phasing below Athena 2's 35 km park (> 12.9 km over 7.1 km peaks).
ASCENT_FLOOR_DV_MS = 1100.0  # Minimum Ascent KER dV preserved during Ascent -> Descent cross-transfer.
ASCENT_TRANSFER_MIN_SPARE_MS = 200.0
HOP_MIN_SAFE_DV_MS = 420.0
PLANE_ALIGN_MAX_DEG = 1.5
LOR_STANDOFF_M = 90.0

# Hub H4 one-way SW -> NE 4-biome chain (70.5 km total hops, from docs/maps/mun_survey.json).
SITE_1_MIDLAND_CRATERS = ("Midland Craters", -15.00, -172.50)
SITE_2_MIDLANDS = ("Midlands", -10.90, -168.10)
SITE_3_HIGHLANDS = ("Highlands", -7.50, -160.00)
SITE_4_EAST_FARSIDE = ("East Farside Crater", -2.50, -157.50)

SURFACE_EXPS = (MATERIALS, GOO, GRAVIOLI, SEISMOMETER, THERMOMETER, BAROMETER, CREW_REPORT)
REPEATABLE_SURFACE_EXPS = (GRAVIOLI, SEISMOMETER, THERMOMETER, BAROMETER, CREW_REPORT)


def _arm_phoebe_stage(craft, role: str) -> int:
    """Lock mk1-3pod control and arm ONLY the engines belonging to `role` ('descent' or 'ascent').

    Distinguishes Phoebe 3's identical `liquidEngine3.v2` parts by immutable parent part:
      - Descent Terriers (2x): parent == 'EnginePlate2'
      - Ascent Terrier  (1x): parent == 'EnginePlate1p5'
    """
    v = craft.vessel
    pods = v.parts.with_name("mk1-3pod")
    if pods and v.parts.controlling != pods[0]:
        v.parts.controlling = pods[0]
        log.info("Control point set to %s.", pods[0].title)
    elif not pods:
        craft.set_control_from_root()
    v.control.throttle = 0.0

    descent_terriers = [
        e
        for e in v.parts.engines
        if e.part.name == "liquidEngine3.v2" and e.part.parent is not None and e.part.parent.name == "EnginePlate2"
    ]
    ascent_terriers = [
        e
        for e in v.parts.engines
        if e.part.name == "liquidEngine3.v2" and e.part.parent is not None and e.part.parent.name == "EnginePlate1p5"
    ]

    if role == "descent":
        for eng in ascent_terriers:
            if eng.active:
                eng.active = False
        if not descent_terriers:
            craft.abort("No Descent Stage Terriers (parent=EnginePlate2) found on Phoebe 3.")

        ascent_plates = v.parts.with_name("EnginePlate1p5")
        chutes = v.parts.with_name("RC.stack")
        ascent_floor = max(
            [p.stage for p in ascent_plates]
            + [e.part.stage for e in ascent_terriers]
            + [p.stage for p in chutes]
            + [0]
        )
        descent_stage = max(e.part.stage for e in descent_terriers)
        if descent_stage > ascent_floor:
            while v.control.current_stage > descent_stage:
                craft.stage_next(settle_s=0.3)

        newly = 0
        for eng in descent_terriers:
            if not eng.active:
                eng.active = True
                newly += 1
        for eng in ascent_terriers:
            if eng.active:
                eng.active = False
        active_n = sum(1 for e in descent_terriers if e.active)
        if active_n < 2:
            craft.abort(f"Expected 2 active Descent Terriers (parent=EnginePlate2), got {active_n}.")
        if newly:
            log.info("Armed %d Descent Stage Terrier(s) (Ascent Terrier safed).", active_n)
        return active_n

    if role == "ascent":
        if v.parts.with_name("Rockomax8BW"):
            craft.abort("Descent Stage (Rockomax8BW) still attached — decouple EnginePlate1p5 before arming Ascent.")
        craft.activate_engines(part_name="liquidEngine3.v2")
        active_n = sum(1 for e in v.parts.engines if e.active and e.has_fuel)
        if active_n < 1:
            craft.abort("Phoebe 3 Ascent Stage Terrier failed to arm (or has no fuel).")
        return active_n

    craft.abort(f"Unknown Phoebe 3 stage role '{role}'.")
    return 0


def _collect_dual_surface_science(craft) -> list[str]:
    """Collect two Mun surface science stacks into Phoebe 3's 2x ScienceBox; return leftover sensor titles."""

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
        log.warning("Expected 2x ScienceBox on Phoebe 3 (found %d); collecting single stack.", len(boxes))

    # Pre-pass hygiene: collect leftover sensor data into ScienceBoxes and clear already-duplicated repeatables.
    stale_repeatables = [
        e for e in craft.vessel.parts.experiments if _matches(e, REPEATABLE_SURFACE_EXPS) and e.has_data and not e.inoperable
    ]
    if stale_repeatables and boxes:
        for box in boxes:
            _trigger_box(box)
        for exp in craft.vessel.parts.experiments:
            if _matches(exp, REPEATABLE_SURFACE_EXPS) and exp.has_data and not exp.inoperable:
                try:
                    exp.dump()
                except Exception as exc:
                    log.warning("Could not clear stale repeatable sensor %s (%s).", exp.title, exc)

    # Pass 1 -> ScienceBox #1; Pass 2 -> ScienceBox #2 (re-trigger #1 for KSP ESU ping-pong).
    craft.do_science(experiments=SURFACE_EXPS, on_data=KEEP, force=True, one_per_type=True)
    if boxes:
        _trigger_box(boxes[0])
    if len(boxes) >= 2:
        craft.do_science(experiments=SURFACE_EXPS, on_data=KEEP, force=True, one_per_type=True)
        _trigger_box(boxes[1])
        _trigger_box(boxes[0])

    leftover = [e.title for e in craft.vessel.parts.experiments if _matches(e, SURFACE_EXPS) and e.has_data]
    if leftover:
        log.warning(
            "Uncollected Copy #2 on sensor(s) at %s: %s — have Scientist EVA Take Data -> Store in Phoebe-ESU#2.",
            craft.vessel.biome,
            ", ".join(leftover),
        )
    log.info("Dual-copy Mun surface science collected at %s (%s).", craft.vessel.biome, _box_counts(boxes))
    return leftover


def _refine_biome_site(
    body,
    target_biome: str,
    anchor_lat: float,
    anchor_lon: float,
    *,
    radius_deg: float = 1.5,
    step_deg: float = 0.25,
) -> tuple[float, float, float, float]:
    """Scan a live fine grid around `(anchor_lat, anchor_lon)` and snap to the flattest interior `target_biome` point."""
    target_l = target_biome.strip().lower()
    steps = max(1, int(round(radius_deg / step_deg)))
    best_key: tuple[bool, bool, float] | None = None
    best_val: tuple[float, float, float, float] | None = None

    for i in range(-steps, steps + 1):
        lat = anchor_lat + i * step_deg
        if abs(lat) > 75.0:
            continue
        for j in range(-steps, steps + 1):
            lon = ((anchor_lon + j * step_deg + 180.0) % 360.0) - 180.0
            if str(body.biome_at(lat, lon)).strip().lower() != target_l:
                continue

            # Prefer strictly interior cells (all +/-0.08 deg neighbors inside target_biome).
            interior = all(
                str(body.biome_at(lat + dla, ((lon + dlo + 180.0) % 360.0) - 180.0)).strip().lower() == target_l
                for dla, dlo in ((0.08, 0.0), (-0.08, 0.0), (0.0, 0.08), (0.0, -0.08))
            )
            center_slope = site_slope_deg(body, lat, lon)
            dist_deg = math.hypot(lat - anchor_lat, lon - anchor_lon)
            # Lossless lower-bound prune: skip 4-neighbor slope & relief RPCs when center_slope alone cannot beat best.
            lb_key = (not interior, center_slope > 4.5, center_slope + 0.25 * dist_deg)
            if best_key is not None and lb_key >= best_key:
                continue

            max_slope = max(
                center_slope,
                site_slope_deg(body, lat + 0.08, lon),
                site_slope_deg(body, lat - 0.08, lon),
                site_slope_deg(body, lat, lon + 0.08),
                site_slope_deg(body, lat, lon - 0.08),
            )
            relief_m = site_relief_m(body, lat, lon, ring_deg=0.6)
            score = max_slope + 0.002 * relief_m + 0.25 * dist_deg
            key = (not interior, max_slope > 4.5, score)
            if best_key is None or key < best_key:
                best_key = key
                best_val = (lat, lon, max_slope, float(body.surface_height(lat, lon)))

    if best_val is not None:
        lat, lon, slp, elev = best_val
        log.info(
            "Refined '%s' target near (%+.2f, %+.2f) -> (%+.3f, %+.3f) | slope %.1f deg | elev %.0f m.",
            target_biome,
            anchor_lat,
            anchor_lon,
            lat,
            lon,
            slp,
            elev,
        )
        return best_val

    log.warning(
        "Fine-grid scan found no '%s' cell within %.1f deg of (%+.2f, %+.2f) — using survey anchor.",
        target_biome,
        radius_deg,
        anchor_lat,
        anchor_lon,
    )
    return (anchor_lat, anchor_lon, site_slope_deg(body, anchor_lat, anchor_lon), float(body.surface_height(anchor_lat, anchor_lon)))


with Mission("Artemis 3 Phoebe") as mission:
    craft = mission.craft()
    ctx = mission.ctx
    assert ctx is not None

    def _is_descent_part(part) -> bool:
        cur = part
        while cur is not None:
            if cur.name in ("EnginePlate1p5", "Rockomax8BW", "EnginePlate2"):
                return True
            cur = cur.parent
        return False

    def _stage_lf_stats() -> tuple[float, float, float, float]:
        """Return `(descent_lf, descent_cap, ascent_lf, ascent_cap)` across Phoebe 3's LFO tanks."""
        d_lf = d_cap = a_lf = a_cap = 0.0
        for p in craft.vessel.parts.all:
            if p.name in ("Rockomax8BW", "fuelTankSmall") or (
                p.name == "restock-fueltank-sphere-125-1" and _is_descent_part(p)
            ):
                d_lf += float(p.resources.amount("LiquidFuel"))
                d_cap += float(p.resources.max("LiquidFuel"))
            elif p.name in ("Size1p5.Tank.02", "Size1p5.Tank.01") or (
                p.name == "restock-fueltank-sphere-125-1" and not _is_descent_part(p)
            ):
                a_lf += float(p.resources.amount("LiquidFuel"))
                a_cap += float(p.resources.max("LiquidFuel"))
        return d_lf, d_cap, a_lf, a_cap

    def _ascent_stage_dv_ms() -> float:
        """Return Ascent stage vacuum delta-v (m/s) via KER using live Ascent Terrier part.stage."""
        v = craft.vessel
        ascent_stages = {
            e.part.stage
            for e in v.parts.engines
            if e.part.name == "liquidEngine3.v2"
            and e.part.parent is not None
            and e.part.parent.name == "EnginePlate1p5"
        }
        if not ascent_stages:
            ascent_stages = {p.stage for p in v.parts.with_name("EnginePlate1p5")}
        try:
            ker = getattr(ctx.conn, "kerbal_engineer_redux", None)
            if ker is not None and ker.available:
                stages = list(ker.stages(v))
                for s in stages:
                    if s.number in ascent_stages and float(s.delta_v) > 0.0:
                        return float(s.delta_v)
        except Exception as exc:
            log.warning("KER Ascent stage query failed: %s", exc)
        # Fallback when KER reports 0 m/s across post-undock inverted EnginePlate1p5:
        # 90 LF (+ 110 Ox) = 1.000 t LFO; Phoebe 3 Ascent dry mass = 4.74 t (3 crew), Terrier Vac Isp = 345 s.
        _, _, a_lf, _ = _stage_lf_stats()
        if a_lf > 0.5:
            prop_t = a_lf / 90.0
            return 345.0 * 9.80665 * math.log((4.74 + prop_t) / 4.74)
        return max(0.0, craft.remaining_dv_ms - craft.stage_dv_ms)

    def _great_circle_km(body, lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        r = float(body.equatorial_radius)
        p1, p2 = math.radians(lat1), math.radians(lat2)
        dp = math.radians(lat2 - lat1)
        dl = math.radians(((lon2 - lon1 + 180.0) % 360.0) - 180.0)
        a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
        return (2.0 * r * math.asin(min(1.0, math.sqrt(max(0.0, a))))) / 1000.0

    def _wait_for_site_daylight(body, lat: float, lon: float, label: str) -> None:
        """Rails-warp in orbit until `(lat, lon)` is sunlit (zenith <= 75 deg) before initial landing."""
        srf = body.reference_frame
        rot_period = float(body.rotational_period)
        sp = ctx.sc.bodies["Sun"].position(srf)
        s_lat_r = math.radians(float(body.latitude_at_position(sp, srf)))
        s_lon = float(body.longitude_at_position(sp, srf))
        lat_r = math.radians(lat)

        def _zenith(dt_s: float) -> float:
            sl = s_lon - (360.0 * dt_s / rot_period)
            c = max(
                -1.0,
                min(1.0, math.sin(lat_r) * math.sin(s_lat_r) + math.cos(lat_r) * math.cos(s_lat_r) * math.cos(math.radians(lon - sl))),
            )
            return math.degrees(math.acos(c))

        z0 = _zenith(0.0)
        if z0 <= 75.0:
            log.info("%s is sunlit (zenith %.1f deg) — proceeding to landing.", label, z0)
            return

        for dt in range(300, int(rot_period) + 300, 300):
            if _zenith(float(dt)) <= 72.0:
                log.info("Warping %.1f h in Mun orbit for morning daylight at %s (zenith %.1f -> %.1f deg).", dt / 3600.0, label, z0, _zenith(float(dt)))
                warp_to(ctx, ctx.sc.ut + float(dt), lead_s=30.0, label=f"Mun daylight ({label})")
                return

    def _run_site_eva_checkpoint(
        site_idx: int,
        site_biome: str,
        *,
        next_site: tuple[str, float, float] | None,
        is_final_site: bool = False,
    ) -> None:
        """Run dual surface science and present ONE crisp EVA (+ fuel cross-transfer / top-off) handover."""
        leftover = _collect_dual_surface_science(craft)
        d_lf, _, a_lf, a_cap = _stage_lf_stats()
        descent_dv = craft.stage_dv_ms
        ascent_dv = _ascent_stage_dv_ms()
        body = craft.vessel.orbit.body
        fl = craft.vessel.flight(body.reference_frame)

        leftover_line = (
            f"  * UNCOLLECTED COPY #2 ON SENSORS ({', '.join(leftover)}): Scientist EVA Take Data -> Phoebe-ESU#2.\n"
            if leftover
            else ""
        )

        fuel_line = ""
        if next_site is not None:
            next_name, nlat, nlon = next_site
            dist_km = _great_circle_km(body, float(fl.latitude), float(fl.longitude), nlat, nlon)
            ideal_dv = minimum_energy_hop_dv(
                float(body.equatorial_radius), float(body.gravitational_parameter), dist_km * 1000.0
            )
            req_dv = 1.40 * ideal_dv + 40.0
            ascent_spare = ascent_dv - ASCENT_FLOOR_DV_MS
            log.info(
                "Site #%d budget for next hop ('%s', %.1f km): Descent %.0f m/s vs req %.0f m/s | Ascent %.0f m/s (spare %.0f m/s).",
                site_idx,
                next_name,
                dist_km,
                descent_dv,
                req_dv,
                ascent_dv,
                ascent_spare,
            )
            if descent_dv < req_dv and ascent_spare >= ASCENT_TRANSFER_MIN_SPARE_MS:
                fuel_line = (
                    f"  * FUEL CROSS-TRANSFER (Ascent -> Descent): Descent {descent_dv:.0f} m/s < {req_dv:.0f} m/s "
                    f"for {dist_km:.0f} km hop to {next_name} (Ascent {ascent_dv:.0f} m/s, {ascent_spare:.0f} m/s spare).\n"
                    f"    Alt+Right-Click Ascent FL-TX440/TX220 -> Descent X200-8/FL-T200 while keeping Ascent >= {ASCENT_FLOOR_DV_MS:.0f} m/s.\n"
                )
        elif is_final_site:
            ascent_room = max(0.0, a_cap - a_lf)
            if d_lf > 5.0 and ascent_room > 5.0:
                xfer_lf = min(d_lf, ascent_room)
                fuel_line = (
                    f"  * REVERSE FUEL TOP-OFF (Descent -> Ascent): {d_lf:.1f} LF left in Descent tanks and "
                    f"{ascent_room:.1f} LF room in Ascent tanks! Alt+Right-Click Descent X200-8/FL-T200 -> Ascent\n"
                    f"    FL-TX440/TX220 to transfer ~{xfer_lf:.0f} LF (+ Ox) back to Ascent before FITH liftoff!\n"
                )

        reset_note = (
            "     and RESET used SC-9001 Science Jr. + Mystery Goo canisters for the next hop.\n"
            if not is_final_site
            else "     (final site — confirm all Descent-stage science is collected into Ascent ScienceBox #1 & #2!).\n"
        )
        next_action = (
            f"hop to Site #{site_idx + 1} ({next_site[0]})"
            if next_site is not None
            else f"zero-plane-change FITH liftoff to {ASCENT_ORBIT_ALT_KM:.0f} km Mun orbit"
        )

        if not mission.dry_run:
            mission.disarm_all()
            clear_nodes(ctx)
            set_smart_ass(ctx, "off")
            craft.vessel.control.throttle = 0.0
            craft.vessel.control.sas = True
            mission.wait_for_player(
                f"Site #{site_idx} landed on Mun '{craft.vessel.biome}' (target '{site_biome}') — dual science collected.\n"
                f"Fuel: Descent KER {descent_dv:.0f} m/s ({d_lf:.0f} LF) | Ascent KER {ascent_dv:.0f} m/s ({a_lf:.0f}/{a_cap:.0f} LF).\n"
                f"{leftover_line}"
                f"{fuel_line}"
                "  1. EVA: Collect Surface Sample (x2 -> store in Phoebe-ESU#1 & #2 / mk1-3pod), EVA Report,\n"
                f"     optional Flag{' / Breaking Ground kit' if site_idx == 1 else ''},\n"
                f"{reset_note}"
                "  2. Board ALL crew back inside Phoebe 3 mk1-3pod, retract ladders, and press Continue\n"
                f"     for {next_action}."
            )

        craft.require_vessel(part_name="mk1-3pod", min_crew=1)
        _arm_phoebe_stage(craft, "descent")
        time.sleep(0.4)

        # Safety guard: ensure Ascent Stage was never accidentally drained below 1,100 m/s Mun floor.
        while not mission.dry_run and _ascent_stage_dv_ms() < ASCENT_FLOOR_DV_MS:
            cur_asc = _ascent_stage_dv_ms()
            mission.wait_for_player(
                f"SAFETY GUARD: Ascent Stage KER dV ({cur_asc:.0f} m/s) is below {ASCENT_FLOOR_DV_MS:.0f} m/s Mun floor. "
                "Transfer LFO from Descent -> Ascent until Ascent >= 1,100 m/s, then press Continue."
            )
            craft.require_vessel(part_name="mk1-3pod", min_crew=1)
            _arm_phoebe_stage(craft, "descent")
            time.sleep(0.4)

    def _run_biome_hop(
        site_idx: int,
        site_spec: tuple[str, float, float],
        *,
        next_site: tuple[str, float, float] | None,
        photo_label: str,
        is_final_site: bool = False,
    ) -> None:
        target_biome, anchor_lat, anchor_lon = site_spec
        craft.require_vessel(part_name="mk1-3pod", min_crew=1)
        if craft.body_name != "Mun":
            craft.abort(f"Expected Mun surface for Site #{site_idx} hop, currently at {craft.body_name}.")
        if craft.vessel.situation.name != "landed":
            craft.abort(f"Expected landed state before Site #{site_idx} hop, currently '{craft.vessel.situation.name}'.")

        _arm_phoebe_stage(craft, "descent")
        body = craft.vessel.orbit.body
        srf = body.reference_frame
        fl_before = craft.vessel.flight(srf)
        lat0, lon0 = float(fl_before.latitude), float(fl_before.longitude)
        tlat, tlon, _, _ = _refine_biome_site(body, target_biome, anchor_lat, anchor_lon)
        dist_km = _great_circle_km(body, lat0, lon0, tlat, tlon)
        ideal_dv = minimum_energy_hop_dv(
            float(body.equatorial_radius), float(body.gravitational_parameter), dist_km * 1000.0
        )
        req_dv = 1.38 * ideal_dv + 30.0
        dv_before = craft.stage_dv_ms

        if dv_before < max(HOP_MIN_SAFE_DV_MS, req_dv):
            log.warning(
                "Skipping Site #%d hop ('%s', %.1f km): Descent KER dV %.0f m/s < required %.0f m/s — "
                "proceeding toward FITH ascent.",
                site_idx,
                target_biome,
                dist_km,
                dv_before,
                max(HOP_MIN_SAFE_DV_MS, req_dv),
            )
            return

        res = craft.hop_to(tlat, tlon, touchdown_speed=0.6, clearance_m=60.0)
        if not isinstance(res, Ok):
            craft.abort(f"Site #{site_idx} hop ('{target_biome}', {dist_km:.1f} km) failed: {res}")

        fl_after = craft.vessel.flight(srf)
        miss_m = _great_circle_km(body, float(fl_after.latitude), float(fl_after.longitude), tlat, tlon) * 1000.0
        dv_after = craft.stage_dv_ms
        dv_spent = max(0.0, dv_before - dv_after)
        log.info(
            "Site #%d hop COMPLETE -> '%s' (%.1f km | dV %.0f m/s vs ideal %.0f m/s | miss %.1f m | rem %.0f m/s).",
            site_idx,
            craft.vessel.biome,
            dist_km,
            dv_spent,
            ideal_dv,
            miss_m,
            dv_after,
        )
        craft.screenshot(photo_label)
        _run_site_eva_checkpoint(site_idx, target_biome, next_site=next_site, is_final_site=is_final_site)

    def _find_athena_in_mun_soi():
        """Locate orbiting Athena 2 CSM in Mun SOI without matching landed Artemis 2 BG station or debris."""
        cands = []
        for v in ctx.sc.vessels:
            try:
                if v == ctx.vessel or v.orbit.body.name != "Mun" or v.situation.name != "orbiting":
                    continue
                nl = v.name.lower()
                if any(bad in nl for bad in ("debris", "flag", "phoebe", "lander", "iris", "s2", "booster")):
                    continue
                if any(good in nl for good in ("artemis 3", "athena", "artemis")):
                    cands.append(v)
            except Exception:
                continue
        if not cands:
            avail = [(v.name, v.situation.name) for v in ctx.sc.vessels if v != ctx.vessel and v.orbit.body.name == "Mun"]
            craft.abort(f"Could not find orbiting Athena 2 / Artemis 3 in Mun SOI. Mun vessels: {avail}")

        def _csm_sort_key(v):
            try:
                has_crew = v.crew_count > 0
            except Exception:
                has_crew = False
            nl = v.name.lower()
            return (
                "artemis 3" not in nl and "athena" not in nl,
                not has_crew,
                v.orbit.apoapsis_altitude,
            )

        cands.sort(key=_csm_sort_key)
        return cands[0]

    def _align_and_tangent_heading(target) -> float:
        """Wait on surface for zero-plane-change window under `target` and return exact tangent liftoff heading."""

        def _dot(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
            return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]

        def _cross(a: tuple[float, float, float], b: tuple[float, float, float]) -> tuple[float, float, float]:
            return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])

        def _norm(vec: tuple[float, float, float]) -> tuple[float, float, float]:
            mag = math.sqrt(_dot(vec, vec))
            return (0.0, 0.0, 0.0) if mag < 1e-12 else (vec[0] / mag, vec[1] / mag, vec[2] / mag)

        body = ctx.vessel.orbit.body
        non_rot = body.non_rotating_reference_frame
        srf = body.reference_frame
        inc_deg = math.degrees(target.orbit.inclination)
        eff_inc = min(inc_deg, 180.0 - inc_deg)
        h_hat = _norm(_cross(target.position(non_rot), target.velocity(non_rot)))

        if ctx.vessel.situation.name == "landed":
            fl = ctx.vessel.flight(srf)
            lat, lon = float(fl.latitude), float(fl.longitude)
            effective_max_err = max(PLANE_ALIGN_MAX_DEG, max(0.0, abs(lat) - eff_inc) + 1.0)
            r_hat = _norm(ctx.vessel.position(non_rot))
            err_now = math.degrees(math.asin(min(1.0, abs(_dot(r_hat, h_hat)))))
            if err_now > effective_max_err:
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
                    rot_period = float(body.rotational_period)
                    omega = (2.0 * math.pi) / rot_period
                    best_dt = 0
                    best_err = err_now
                    for dt in range(60, int(rot_period) + 1, 60):
                        ang = omega * dt
                        c, s = math.cos(ang), math.sin(ang)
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
                    if best_dt > 30:
                        log.info(
                            "Waiting on Mun surface for zero-plane-change window under '%s': %.2f -> ~%.2f deg in %.1f h.",
                            target.name,
                            err_now,
                            best_err,
                            best_dt / 3600.0,
                        )
                        warp_to(ctx, ctx.sc.ut + float(best_dt), lead_s=15.0, label="Mun zero-plane-change window")

        fl = ctx.vessel.flight(srf)
        lat, lon = float(fl.latitude), float(fl.longitude)
        r_hat = _norm(ctx.vessel.position(non_rot))
        t_hat = _norm(_cross(h_hat, r_hat))
        p_here = body.surface_position(lat, lon, non_rot)
        p_east = body.surface_position(lat, lon + 0.5, non_rot)
        d_e = (p_east[0] - p_here[0], p_east[1] - p_here[1], p_east[2] - p_here[2])
        er = _dot(d_e, r_hat)
        east_hat = _norm((d_e[0] - er * r_hat[0], d_e[1] - er * r_hat[1], d_e[2] - er * r_hat[2]))
        p_n = body.surface_position(lat + 0.5, lon, non_rot) if lat <= 89.0 else body.surface_position(lat - 0.5, lon, non_rot)
        sign_n = 1.0 if lat <= 89.0 else -1.0
        d_n = (sign_n * (p_n[0] - p_here[0]), sign_n * (p_n[1] - p_here[1]), sign_n * (p_n[2] - p_here[2]))
        nr = _dot(d_n, r_hat)
        ne = _dot(d_n, east_hat)
        north_hat = _norm((d_n[0] - nr * r_hat[0] - ne * east_hat[0], d_n[1] - nr * r_hat[1] - ne * east_hat[1], d_n[2] - nr * r_hat[2] - ne * east_hat[2]))
        heading = math.degrees(math.atan2(_dot(t_hat, east_hat), _dot(t_hat, north_hat))) % 360.0
        log.info("Target '%s' inc=%.1f deg at lat=%+.2f deg -> exact tangent liftoff heading %.1f deg.", target.name, inc_deg, lat, heading)
        return heading

    if mission.step("land_site_1_midland_craters"):
        craft.require_vessel(part_name="mk1-3pod", min_crew=1)
        if craft.vessel.parts.with_name("command-25-1") or craft.vessel.parts.with_name("service-tank-375"):
            craft.abort("Phoebe 3 is still attached to Athena 2 or Kronos S2 — undock and switch to solo Phoebe 3 first.")
        if craft.body_name != "Mun":
            craft.abort(f"Expected Mun SOI for Site #1 landing, currently at {craft.body_name}.")

        # Unconditional post-separation arming (Rule 4): lock mk1-3pod, deploy payload, arm Descent Terriers only.
        craft.deploy_payload(open_bays=False)
        _arm_phoebe_stage(craft, "descent")

        if craft.vessel.situation.name != "landed":
            body = craft.vessel.orbit.body
            biome1, lat1_a, lon1_a = SITE_1_MIDLAND_CRATERS
            lat1, lon1, _, _ = _refine_biome_site(body, biome1, lat1_a, lon1_a, radius_deg=1.5, step_deg=0.25)
            _wait_for_site_daylight(body, lat1, lon1, "Site #1 Midland Craters")
            res = craft.land(lat=lat1, lon=lon1, daylight="prefer", touchdown_speed=0.5)
            if not isinstance(res, Ok):
                craft.abort(f"Site #1 Midland Craters landing failed: {res}")

        craft.screenshot("phoebe_3_site_1_midland_craters")
        _run_site_eva_checkpoint(1, SITE_1_MIDLAND_CRATERS[0], next_site=SITE_2_MIDLANDS)

    if mission.step("hop_site_2_midlands"):
        _run_biome_hop(
            2,
            SITE_2_MIDLANDS,
            next_site=SITE_3_HIGHLANDS,
            photo_label="phoebe_3_site_2_midlands",
        )

    if mission.step("hop_site_3_highlands"):
        _run_biome_hop(
            3,
            SITE_3_HIGHLANDS,
            next_site=SITE_4_EAST_FARSIDE,
            photo_label="phoebe_3_site_3_highlands",
        )

    if mission.step("hop_site_4_east_farside"):
        _run_biome_hop(
            4,
            SITE_4_EAST_FARSIDE,
            next_site=None,
            photo_label="phoebe_3_site_4_east_farside",
            is_final_site=True,
        )

    if mission.step("fith_ascent"):
        craft.require_vessel(part_name="mk1-3pod", min_crew=1)
        if craft.body_name != "Mun":
            craft.abort(f"Expected Mun surface/SOI for FITH ascent, currently at {craft.body_name}.")

        # Pre-separation reverse LFO top-off safety guard: if a final hop was skipped (or fuel was left
        # behind in Descent tanks while Ascent has headroom), pause once so usable LFO is never jettisoned.
        if craft.vessel.parts.with_name("Rockomax8BW") and not mission.dry_run:
            d_lf, _, a_lf, a_cap = _stage_lf_stats()
            ascent_room = max(0.0, a_cap - a_lf)
            if d_lf > 5.0 and ascent_room > 5.0:
                xfer_lf = min(d_lf, ascent_room)
                mission.disarm_all()
                clear_nodes(ctx)
                set_smart_ass(ctx, "off")
                craft.vessel.control.throttle = 0.0
                craft.vessel.control.sas = True
                mission.wait_for_player(
                    f"Pre-FITH reverse fuel top-off guard: {d_lf:.1f} LF remains in Descent tanks with "
                    f"{ascent_room:.1f} LF headroom in Ascent tanks ({a_lf:.0f}/{a_cap:.0f} LF).\n"
                    f"Alt+Right-Click Descent X200-8/FL-T200 -> Ascent FL-TX440/TX220 to transfer ~{xfer_lf:.0f} LF "
                    "(+ Ox) before jettisoning the Descent Stage, then press Continue for liftoff."
                )
                craft.require_vessel(part_name="mk1-3pod", min_crew=1)

        # Final Descent-sensor audit so zero science is jettisoned with the Descent Stage.
        leftover_descent = [
            e.title for e in craft.vessel.parts.experiments if _is_descent_part(e.part) and e.has_data
        ]
        if leftover_descent:
            log.warning("Collecting last-minute Descent-stage sensor data before FITH: %s.", ", ".join(leftover_descent))
            _collect_dual_surface_science(craft)

        target_csm = _find_athena_in_mun_soi()
        heading_deg = _align_and_tangent_heading(target_csm)
        ctx.wait_for_comms()

        # Control-before-decouple (Rule 4): lock retained mk1-3pod and safe Descent Terriers, then decouple
        # EnginePlate1p5 directly BEFORE activating Ascent Terrier (prevents exhaust impingement on CargoStorageUnit).
        v = craft.vessel
        pods = v.parts.with_name("mk1-3pod")
        if pods:
            v.parts.controlling = pods[0]
        v.control.throttle = 0.0
        for eng in v.parts.engines:
            if eng.part.name == "liquidEngine3.v2" and eng.part.parent and eng.part.parent.name == "EnginePlate2" and eng.active:
                eng.active = False

        if v.parts.with_name("Rockomax8BW"):
            ascent_plates = v.parts.with_name("EnginePlate1p5")
            if not ascent_plates:
                craft.abort("Descent Stage (Rockomax8BW) present but EnginePlate1p5 missing — cannot separate Ascent Stage.")
            for ep in ascent_plates:
                if ep.decoupler is not None and not ep.decoupler.decoupled:
                    log.info("Separating Phoebe 3 Descent Stage directly via %s.", ep.title)
                    ep.decoupler.decouple()
                    time.sleep(0.15)

        # Unconditional post-separation arming (Rule 4 — outside any Descent-presence guard).
        craft.require_vessel(part_name="mk1-3pod", min_crew=1)
        if craft.vessel.parts.with_name("Rockomax8BW"):
            craft.abort("Descent Stage (Rockomax8BW) is still attached after EnginePlate1p5 decouple.")
        _arm_phoebe_stage(craft, "ascent")
        log.info("Phoebe 3 Ascent Stage separated & armed (Ascent Terrier KER dV %.0f m/s).", craft.stage_dv_ms)

        if craft.vessel.situation.name == "landed" or craft.vessel.orbit.periapsis_altitude / 1000.0 < 12.0:
            res = craft.liftoff_to_orbit(
                alt_km=ASCENT_ORBIT_ALT_KM,
                heading_deg=heading_deg,
                stage_on_liftoff=False,
            )
            if not isinstance(res, Ok):
                craft.abort(f"Phoebe 3 Ascent liftoff to {ASCENT_ORBIT_ALT_KM:.0f} km Mun orbit failed: {res}")

        # Unconditional post-liftoff validation & arming (Rule 4).
        craft.require_vessel(part_name="mk1-3pod", min_crew=1)
        _arm_phoebe_stage(craft, "ascent")

        craft.screenshot("phoebe_3_ascent_orbit")
        o = craft.vessel.orbit
        log.info(
            "Phoebe 3 Ascent Stage in %.1f x %.1f km Mun orbit (inc %.1f deg | KER dV %.0f m/s).",
            o.apoapsis_altitude / 1000.0,
            o.periapsis_altitude / 1000.0,
            math.degrees(o.inclination),
            craft.stage_dv_ms,
        )

    if mission.step("lor_dock"):
        craft.require_vessel(part_name="mk1-3pod", min_crew=1)
        if craft.body_name != "Mun":
            craft.abort(f"Expected Mun orbit for LOR docking, currently at {craft.body_name}.")
        _arm_phoebe_stage(craft, "ascent")

        target_csm = _find_athena_in_mun_soi()
        rel_inc = math.degrees(craft.vessel.orbit.relative_inclination(target_csm.orbit))
        if rel_inc > 0.5:
            log.info("Matching Mun orbital plane with '%s' (rel inc %.2f deg -> 0 deg).", target_csm.name, rel_inc)
            ctx.sc.target_vessel = target_csm
            time.sleep(0.2)
            clear_nodes(ctx)
            op = ctx.mj.maneuver_planner.operation_plane
            op.time_selector.time_reference = ctx.mj.TimeReference.rel_nearest_ad
            op.make_nodes()
            if op.error_message:
                clear_nodes(ctx)
                craft.abort(f"MechJeb OperationPlane against '{target_csm.name}' failed: {op.error_message}")
            nodes = craft.vessel.control.nodes
            if not nodes:
                craft.abort(f"OperationPlane against '{target_csm.name}' created no maneuver node.")
            dv = float(nodes[0].delta_v)
            wait_s = float(nodes[0].ut - ctx.sc.ut)
            if dv > 350.0 or wait_s < -5.0 or wait_s > 7200.0:
                clear_nodes(ctx)
                craft.abort(f"LOR plane-match node out of guard bounds (dV={dv:.1f} m/s, T-{wait_s:.0f} s).")
            res = execute_next_node(ctx, wait_comms=True)
            clear_nodes(ctx)
            if not isinstance(res, Ok):
                craft.abort(f"LOR plane-match burn failed: {res}")

        # Open Phoebe 3's shielded nose port (dockingPort1) if still closed before rendezvous/docking.
        for dp in craft.vessel.parts.docking_ports:
            if dp.has_shield and dp.shielded:
                log.info("Opening shielded docking port (%s) for Mun LOR.", dp.part.title)
                dp.shielded = False
                time.sleep(2.5)

        res = craft.rendezvous(target_csm.name, body="Mun", distance_m=LOR_STANDOFF_M)
        if not isinstance(res, Ok):
            craft.abort(f"Mun LOR rendezvous with '{target_csm.name}' failed: {res}")

        res = craft.dock_with(target_csm.name, body="Mun", speed_limit=0.4, auto_select_port=True)
        if not isinstance(res, Ok):
            craft.abort(f"Mun LOR hard-dock with '{target_csm.name}' failed: {res}")
        time.sleep(2.0)
        craft.screenshot("phoebe_3_mun_lor_dock")
        log.info(
            "Mun LOR COMPLETE: Phoebe 3 hard-docked to '%s'. Transfer crew + all 4-biome science into "
            "Athena 2, undock spent Phoebe 3 ascent stage, and press Continue in artemis_3.py.",
            target_csm.name,
        )
