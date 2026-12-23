#!/usr/bin/env python3
"""Standalone pure-Python verification suite for the Pure 3.75 m Flat-Top Mk3 Lander Can.

Run inside sandbox before invoking Blender:
    .venv/bin/python mods/OOPS_Parts/mk3_lander/test_kinematics.py
"""

from __future__ import annotations

import math
from pathlib import Path
import sys

_ROOT = Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from mods.OOPS_Parts.mk3_lander.kinematics import (
    CORE_LOFT_STATIONS,
    MK3_PARAMS,
    compute_window_quads,
    core_section_ring,
    evaluate_sightlines,
    iter_all_locker_checks,
    locker_door_point_world,
    min_door_to_rcs_clearance_m,
    porch_point_world,
    rcs_lander_centers,
    solve_porch_stay,
    summarize_phase1_metrics,
)
from mods.OOPS_Parts.mk3_lander.zones.contracts import (
    CONTRACTS,
    check_point_inside_lander_cabin,
)


def main() -> int:
    p = MK3_PARAMS
    checks = 0

    # 1. Squat Pure-Lander Envelope (3.750 m OD x 1.90..2.05 m H, H/D in [0.51, 0.55])
    assert abs(p.lander_diameter - 3.750) < 1e-9
    assert abs((p.z_top - p.z_bottom) - p.total_height) < 1e-9
    assert 1.90 <= p.total_height <= 2.05, f"Height {p.total_height} outside squat target [1.90, 2.05]"
    assert 0.50 <= (p.total_height / p.lander_diameter) <= 0.55
    checks += 4

    # 2. Pure-Lander Hull-Conforming ReStock 3+2 Window Suite on R = 1.875 m Cylinder (Zero Indented Pocket!)
    windows = compute_window_quads(p)
    assert set(windows.keys()) == {"center_brow", "port_brow", "stbd_brow", "port_chin", "stbd_chin"}
    assert 0.010 <= p.window_bezel_protrude <= 0.022
    assert 0.015 <= p.window_glass_inset <= 0.025
    checks += 3

    for wname, wq in windows.items():
        # Every window corner sits cleanly ON the R = 1.875 m exterior cylinder (zero inward dent!)
        for pt in wq.corners:
            r_xy = math.hypot(pt[0], pt[1])
            assert abs(r_xy - p.lander_radius) < 1e-6, f"{wname} corner not hull-conforming: R={r_xy:.4f} m"
            assert p.z_bottom + 0.20 < pt[2] < p.z_top - 0.20, f"{wname} Z out of barrel envelope"
            checks += 1
        assert abs(wq.tilt_from_vertical_deg) <= 1.0, f"{wname} not hull-conforming: tilt={wq.tilt_from_vertical_deg:.1f}"
        # Every window stays cleanly inside the +/-43 deg nose arc & >= 10 deg clear of corner RCS pods (+/-54 deg)
        for az_deg, _ in wq.az_z_corners:
            assert abs(az_deg) <= CONTRACTS.nose_az_half_deg - 4.0, f"{wname} crowds nose arc edge: {az_deg:.1f} deg"
            assert abs(abs(az_deg) - 54.0) >= 12.0, f"{wname} crowds corner RCS pod: {az_deg:.1f} deg"
        checks += 2

    # Crisp mirror symmetry, white A-pillar separation, beltline gap & center nose spine clearance
    assert abs(windows["port_brow"].center[0] + windows["stbd_brow"].center[0]) < 1e-9
    assert abs(windows["port_chin"].center[0] + windows["stbd_chin"].center[0]) < 1e-9
    assert (p.az_cheek_in_bot_deg - p.az_center_bot_deg) >= 3.0, "A-pillar between center and cheek panes too thin"
    assert (p.z_brow_bot - p.z_chin_top) >= 0.160, "White beltline between upper brow and lower chin ports too thin"
    stbd_inner_x = min(c[0] for c in windows["stbd_chin"].corners)
    port_inner_x = max(c[0] for c in windows["port_chin"].corners)
    assert stbd_inner_x >= p.chin_spine_half_x
    assert port_inner_x <= -p.chin_spine_half_x
    # Chin LED clearance below lower chin ports & above lower thermal accent band (-0.745 m)
    assert -0.700 <= CONTRACTS.lander_led_z <= p.z_chin_bot - 0.100
    assert abs(CONTRACTS.lander_led_r - p.lander_radius) < 1e-6
    checks += 8

    # 3. Side ModuleCargoBay bi-fold doors & 8 gas-stay struts (0..108 deg)
    locker_states = 0
    for ang, side, leaf_sign, zs, st in iter_all_locker_checks(p):
        assert st.pin_drift_m < 1e-9, f"Locker pin drift {st.pin_drift_m} at {ang} deg"
        assert st.rod_engagement_ratio >= 0.25
        assert st.stroke_reserve_m >= 0.015
        locker_states += 1
    checks += locker_states

    for side in (-1, +1):
        for leaf_sign in (-1, +1):
            tip = locker_door_point_world(p.locker_half_y - 0.006, 0.0, 0.0, side, leaf_sign, 0.0, p)
            assert abs(tip[1]) >= 0.005
            assert math.hypot(tip[0], tip[1]) <= p.lander_radius
            checks += 2

    for ang in range(0, int(p.locker_door_max_deg) + 1):
        clr = min_door_to_rcs_clearance_m(float(ang), p)
        assert clr >= 0.050, f"Locker door crowds RCS at {ang} deg (clr={clr:.4f} m)"
        checks += 1

    # 4. Aft EVA fold-out patio & twin stay-struts (0..90 deg)
    porch_states = 0
    for ang in range(0, int(p.porch_max_deg) + 1):
        for side in (-1, +1):
            st = solve_porch_stay(float(ang), side, p)
            assert st.pin_drift_m < 1e-9
            assert st.rod_engagement_ratio >= 0.30, f"Porch eng {st.rod_engagement_ratio:.3f} at {ang}"
            assert st.stroke_reserve_m >= 0.015, f"Porch reserve {st.stroke_reserve_m:.4f} at {ang}"
            porch_states += 1
        for along in (0.0, p.porch_depth):
            pt_top = porch_point_world(0.0, along, p.porch_thickness, float(ang), p)
            if pt_top[1] > p.y_aft_bulkhead - 0.05:
                assert pt_top[2] <= (p.eva_hatch_center_z - 0.5 * p.eva_hatch_h) + 1e-6, (
                    f"Porch obstructs EVA hatch at {ang} deg: Z={pt_top[2]:.3f}"
                )
        checks += 1
    checks += porch_states

    assert p.porch_stay_x >= 0.5 * p.eva_hatch_w + 0.050, "Porch stay collides with EVA hatch hinge"
    checks += 1

    for sx in (-1, +1):
        for along in (0.0, p.porch_depth):
            for off in (0.0, p.porch_thickness):
                pt = porch_point_world(sx * 0.5 * p.porch_width_x, along, off, 0.0, p)
                assert math.hypot(pt[0], pt[1]) <= p.lander_radius - 0.03, f"Stowed porch breaches OML: {pt}"
                assert pt[2] >= p.z_bottom + 0.03, f"Stowed porch hits base flange: Z={pt[2]:.3f}"
                checks += 1

    # 5. 3-Seat IVA Containment, Headroom & Sightlines
    assert (p.locker_back_x - p.iva_inner_half_x) >= 0.100
    assert (p.locker_back_x - p.core_outer_half_x) >= 0.030
    assert abs((p.iva_bench_floor_z - p.iva_pilot_floor_z) - 0.180) < 1e-9
    for name, seat, eye in (
        ("Pilot", p.pilot_seat_pos, p.pilot_eye_pos),
        ("Scientist", p.scientist_seat_pos, p.scientist_eye_pos),
        ("Engineer", p.engineer_seat_pos, p.engineer_eye_pos),
    ):
        assert abs(seat[0]) + 0.32 <= p.iva_inner_half_x, f"{name} clips side wall"
        assert eye[2] + 0.20 <= p.iva_ceiling_z, f"{name} head clips ceiling: {eye[2]+0.20:.3f} > {p.iva_ceiling_z}"
        assert seat[1] > p.y_aft_bulkhead + 0.45
        checks += 3

    sl = evaluate_sightlines(p)
    assert sl["pilot_brow_up_deg"] >= 21.0, f"Pilot brow up FOV too low: {sl['pilot_brow_up_deg']:.1f}"
    assert sl["pilot_chin_down_deg"] <= -30.0, f"Pilot chin down FOV too shallow: {sl['pilot_chin_down_deg']:.1f}"
    assert sl["rear_over_pilot_m"] >= 0.015, f"Rear seats lack over-shoulder view: {sl['rear_over_pilot_m']:.3f}"
    checks += 3

    # 6. Inner Pressure Vessel & Zone Contracts + Real KSP Prop Paths
    for y_st, ba in CORE_LOFT_STATIONS:
        for cx, cy, cz in core_section_ring(y_st, p, blend_aft=ba):
            assert math.hypot(cx, cy) <= p.lander_radius - 0.040
            checks += 1

    for sx in (-1, +1):
        for y_r in CONTRACTS.iva_rack_y_range:
            for z_r in CONTRACTS.iva_rack_z_range:
                assert check_point_inside_lander_cabin(sx * CONTRACTS.iva_max_half_x_rack, y_r, z_r, p), (
                    f"IVA rack corner ({sx*CONTRACTS.iva_max_half_x_rack:.3f}, {y_r:.3f}, {z_r:.3f}) breaches shell!"
                )
                checks += 1
    assert CONTRACTS.aft_hatch_max_inward_y < CONTRACTS.iva_aft_wall_y - 0.020
    assert CONTRACTS.rcs_pocket_floor_r < CONTRACTS.rcs_bezel_mount_r - 0.040
    missing_props = [k for k, (_, mp) in CONTRACTS.real_props.items() if not mp.is_file()]
    assert not missing_props, f"Missing real installed KSP prop .mu files: {missing_props}"
    checks += 2 + len(CONTRACTS.real_props)

    rcs_pts = rcs_lander_centers(p)
    assert len(rcs_pts) == 4
    assert abs(sum(pt[0] for pt in rcs_pts)) < 1e-9
    assert abs(sum(pt[1] for pt in rcs_pts)) < 1e-9
    assert abs(sum(pt[2] for pt in rcs_pts)) < 1e-9
    checks += 4

    summary = summarize_phase1_metrics(p)
    print(f"[Mk3 Pure Lander Kinematics] ALL {checks} ASSERTIONS PASSED (0 collisions, 0 drift, 0 pull-out)")
    print(
        f"  Envelope: {summary['lander_diameter_m']:.3f} m OD x {summary['total_height_m']:.3f} m H "
        f"(H/D={summary['aspect_h_over_d']:.3f}) | Top {summary['top_interface_m']:.2f} m"
    )
    print(
        f"  Windows:  hull-conforming R={p.lander_radius:.3f} m (+{p.window_bezel_protrude*1000:.0f} mm bezel, "
        f"{p.window_glass_inset*1000:.0f} mm glass inset) | "
        f"Pilot FOV +{sl['pilot_brow_up_deg']:.1f}° / {sl['pilot_chin_down_deg']:.1f}°"
    )
    print(
        f"  Lockers (8x, 0..108 deg): min eng {summary['locker_min_eng_pct']:.1f}% | "
        f"reserve +{summary['locker_min_reserve_mm']:.1f} mm | drift {summary['locker_max_drift_mm']:.4f} mm | "
        f"RCS clr +{summary['locker_min_rcs_clr_mm']:.1f} mm"
    )
    print(
        f"  EVA Patio (2x, 0..90 deg): min eng {summary['porch_min_eng_pct']:.1f}% | "
        f"reserve +{summary['porch_min_reserve_mm']:.1f} mm | drift {summary['porch_max_drift_mm']:.4f} mm | "
        f"OML margin +{summary['porch_stowed_oml_margin_mm']:.1f} mm | reach {summary['porch_deployed_y_reach_m']:.2f} m"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
