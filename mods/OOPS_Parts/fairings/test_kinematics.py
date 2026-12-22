#!/usr/bin/env python3
"""Unit & parametric kinematic verification suite for OOPS RHF Reusable Hinged Fairings.

Run inside the workspace venv (sandboxed, zero bpy dependency):
    .venv/bin/python mods/OOPS_Parts/fairings/test_kinematics.py
"""

from __future__ import annotations

import math
from pathlib import Path
import sys

_ROOT = Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from mods.OOPS_Parts.fairings.kinematics import (
    DECK_SUBTYPES,
    FAMILY_PARAMS,
    HEIGHT_ORDER,
    HEIGHT_SUBTYPES,
    RHF25_PARAMS,
    RHF37_PARAMS,
    RHF50_PARAMS,
    RHF75_PARAMS,
    leaf_point_world,
    ogive_constants,
    oml_radius_and_slope,
    petal_azimuth_rad,
    petal_point_world,
    piano_knuckle_spans,
    solve_actuator,
    solve_fairing_state,
    verify_fairing,
)


def test_c1_ogive_continuity() -> None:
    """Verify exact C0 and C1 slope continuity at barrel->ogive and ogive->nose cap joins."""
    for part_id, p in FAMILY_PARAMS.items():
        for h_key in HEIGHT_ORDER:
            og = ogive_constants(p, h_key)
            z_og0 = p.ogive_start_z(h_key)
            h_tot = p.total_height(h_key)

            # Base of ogive matches cylinder radius & vertical tangent (slope = 0)
            r0, s0 = oml_radius_and_slope(z_og0 + 1e-6, p, h_key)
            assert abs(r0 - p.radius) < 1e-6, f"{part_id}/{h_key} base radius mismatch: {r0}"
            assert abs(s0) < 1e-4, f"{part_id}/{h_key} base slope nonzero: {s0}"

            # C1 continuity across ogive-to-sphere tangent join
            z_join = z_og0 + og.z_tangent
            r_lo, s_lo = oml_radius_and_slope(z_join - 1e-5, p, h_key)
            r_hi, s_hi = oml_radius_and_slope(z_join + 1e-5, p, h_key)
            assert abs(r_lo - r_hi) < 2e-4, f"{part_id}/{h_key} C0 join break: {r_lo} vs {r_hi}"
            assert abs(s_lo - s_hi) < 5e-3, f"{part_id}/{h_key} C1 slope break: {s_lo} vs {s_hi}"

            # Apex reaches exact height and r -> 0
            r_tip, _ = oml_radius_and_slope(h_tot, p, h_key)
            assert r_tip == 0.0, f"{part_id}/{h_key} apex radius nonzero: {r_tip}"


def test_parametric_petal_counts_and_symmetry() -> None:
    """Verify 2/2/3/4 petal progression per spec.md, exact N-fold symmetry, and N=2 leaf equivalence."""
    expected_petals = {
        "oops-rhf-250": (2, 4, 4),
        "oops-rhf-375": (2, 4, 4),
        "oops-rhf-500": (3, 6, 6),
        "oops-rhf-750": (4, 8, 8),
    }
    assert (
        RHF25_PARAMS.petal_count,
        RHF37_PARAMS.petal_count,
        RHF50_PARAMS.petal_count,
        RHF75_PARAMS.petal_count,
    ) == (2, 2, 3, 4)
    assert (
        RHF25_PARAMS.hinge_knuckle_count,
        RHF37_PARAMS.hinge_knuckle_count,
        RHF50_PARAMS.hinge_knuckle_count,
        RHF75_PARAMS.hinge_knuckle_count,
    ) == (5, 7, 7, 9)

    for part_id, p in FAMILY_PARAMS.items():
        n_petals, n_hinges, n_acts = expected_petals[part_id]
        assert p.petal_count == n_petals, f"{part_id} petal_count {p.petal_count} != {n_petals}"
        assert p.total_hinges == n_hinges, f"{part_id} total_hinges {p.total_hinges} != {n_hinges}"
        assert p.total_actuators == n_acts, f"{part_id} total_actuators {p.total_actuators} != {n_acts}"
        c_spans, l_spans = piano_knuckle_spans(p)
        assert len(c_spans) + len(l_spans) == p.hinge_knuckle_count
        assert len(c_spans) == len(l_spans) + 1
        # Verify strictly non-overlapping alternating interleaving with >= 2 mm axial clearance
        all_spans = sorted([("C", a, b) for a, b in c_spans] + [("L", a, b) for a, b in l_spans], key=lambda x: x[1])
        for (_, _, prev_end), (_, next_start, _) in zip(all_spans, all_spans[1:]):
            assert (next_start - prev_end) * 1000.0 >= 2.0, f"{part_id} knuckle axial clearance < 2 mm"

        # Verify exact N-fold rotational symmetry of opened petal points across all N petals
        for deg in (0, 15, 35, 60, 90):
            pt0 = petal_point_world((p.radius, 0.0, p.total_height("Medium")), 0, deg, p)
            r0 = math.hypot(pt0[0], pt0[1])
            for k in range(1, p.petal_count):
                psi = petal_azimuth_rad(k, p)
                pt_closed_k = (p.radius * math.cos(psi), p.radius * math.sin(psi), p.total_height("Medium"))
                ptk = petal_point_world(pt_closed_k, k, deg, p)
                rk = math.hypot(ptk[0], ptk[1])
                assert abs(rk - r0) < 1e-9, f"{part_id} petal {k} radial symmetry drift @ {deg} deg"
                assert abs(ptk[2] - pt0[2]) < 1e-9, f"{part_id} petal {k} Z symmetry drift @ {deg} deg"

        # Verify N=2 petal_point_world matches leaf_point_world identically
        if p.petal_count == 2:
            for deg in (0, 30, 60, 90):
                for side, k in ((+1, 0), (-1, 1)):
                    sample = (side * 0.65 * p.radius, 0.35 * p.radius, p.z_hinge + 1.2 * p.radius)
                    p_leaf = leaf_point_world(sample, side, deg, p)
                    p_petal = petal_point_world(sample, k, deg, p)
                    for a, b in zip(p_leaf, p_petal):
                        assert abs(a - b) < 1e-9, f"{part_id} side={side} leaf vs petal mismatch"


def test_left_right_mirror_symmetry() -> None:
    """Verify exact mirror symmetry across X=0 for both leaves and all actuator pairs."""
    for part_id, p in FAMILY_PARAMS.items():
        for deg in (0, 15, 30, 60, 90):
            st = solve_fairing_state(deg, p, "Medium")
            assert len(st.actuators_right) == len(st.actuators_left)
            for ar, al in zip(st.actuators_right, st.actuators_left):
                assert abs(ar.p_base[0] + al.p_base[0]) < 1e-9
                assert abs(ar.p_base[1] - al.p_base[1]) < 1e-9
                assert abs(ar.p_base[2] - al.p_base[2]) < 1e-9
                assert abs(ar.p_leaf[0] + al.p_leaf[0]) < 1e-9
                assert abs(ar.p_leaf[1] - al.p_leaf[1]) < 1e-9
                assert abs(ar.p_leaf[2] - al.p_leaf[2]) < 1e-9
                assert abs(ar.length - al.length) < 1e-9, f"{part_id} @ {deg} asym length"


def test_monotonic_actuator_extension() -> None:
    """Actuators must extend monotonically from 0 deg to 90 deg with zero dead-center reversal."""
    for part_id, p in FAMILY_PARAMS.items():
        prev_len = -1.0
        for deg in range(0, 91):
            a = solve_actuator(deg, +1, p.actuator_y_fracs[0] * p.radius, p)
            assert a.length > prev_len, f"{part_id} actuator reversed at {deg} deg"
            prev_len = a.length


def test_full_family_kinematics_and_clearances() -> dict[str, dict[str, float]]:
    """Assert zero drift, >=15% engagement, >=10mm reserve, z>=0, and zero collisions across all 4x5 variants."""
    summary: dict[str, dict[str, float]] = {}
    for part_id, p in FAMILY_PARAMS.items():
        for h_key in HEIGHT_ORDER:
            m = verify_fairing(p, h_key, range(0, 91))
            tag = f"{part_id}/{h_key}"

            # 1. Exact 0.000 mm pin drift
            assert m["max_pin_drift_mm"] < 1e-6, f"{tag} pin drift {m['max_pin_drift_mm']:.6f} mm"

            # 2. >= 15% rod engagement at 90 deg (zero rod pull-out)
            assert m["min_rod_engagement_pct"] >= 15.0, (
                f"{tag} rod engagement {m['min_rod_engagement_pct']:.1f}% < 15%"
            )

            # 3. >= 10 mm stroke reserve & mouth clearance at 0 deg (zero bottom-out)
            assert m["min_stroke_reserve_mm"] >= 10.0, (
                f"{tag} stroke reserve {m['min_stroke_reserve_mm']:.2f} mm < 10 mm"
            )
            assert m["min_mouth_clearance_mm"] >= 10.0, (
                f"{tag} mouth clearance {m['min_mouth_clearance_mm']:.2f} mm < 10 mm"
            )

            # 4. Zero actuator collisions (hinge pin, payload bore, closed hull, collar rim)
            assert m["min_hinge_pin_clearance_mm"] > 15.0, (
                f"{tag} hinge pin clearance {m['min_hinge_pin_clearance_mm']:.1f} mm"
            )
            assert m["min_act_bore_clearance_mm"] > 10.0, (
                f"{tag} payload bore clearance {m['min_act_bore_clearance_mm']:.1f} mm"
            )
            assert m["min_act_deck_clearance_mm"] > 15.0, (
                f"{tag} payload deck clearance {m['min_act_deck_clearance_mm']:.1f} mm"
            )
            assert m["min_act_hull_clearance_mm"] > 5.0, (
                f"{tag} closed hull clearance {m['min_act_hull_clearance_mm']:.1f} mm"
            )
            assert m["min_collar_rim_clearance_mm"] > 0.0, (
                f"{tag} collar rim clearance {m['min_collar_rim_clearance_mm']:.1f} mm"
            )

            # 5. Zero shell encroachment below Z=0 and zero shell-to-collar pinch
            assert m["min_shell_z_mm"] > 0.0, f"{tag} shell dipped below Z=0: {m['min_shell_z_mm']:.1f} mm"
            assert m["min_shell_collar_clearance_mm"] > 0.0, (
                f"{tag} shell-collar pinch: {m['min_shell_collar_clearance_mm']:.2f} mm"
            )

            # 6. Zero neighbor-petal collision, flush piano-hinge protrusion (<= 0 mm), or seam/striker interference
            assert m["hinge_protrusion_mm"] <= 0.0, (
                f"{tag} flush piano hinge protrudes beyond R: +{m['hinge_protrusion_mm']:.2f} mm"
            )
            assert m["min_neighbor_petal_clearance_mm"] >= -1e-6, (
                f"{tag} neighbor-petal overlap: {m['min_neighbor_petal_clearance_mm']:.3f} mm"
            )
            assert m["min_neighbor_open_gap_mm"] > 0.0, (
                f"{tag} neighbor petals fail to part at 1 deg: {m['min_neighbor_open_gap_mm']:.3f} mm"
            )
            assert m["blister_sector_margin_deg"] > 10.0, (
                f"{tag} blister encroaches on neighbor sector: {m['blister_sector_margin_deg']:.1f} deg"
            )
            assert m["min_seam_x_gap_mm"] > 0.0, f"{tag} seam clip: {m['min_seam_x_gap_mm']:.2f} mm"
            assert m["min_striker_x_gap_mm"] > 0.0, f"{tag} striker clip: {m['min_striker_x_gap_mm']:.2f} mm"

            # 7. 100% clear vertical axial payload bore at 90 deg (strictly outside outer radius R!)
            assert m["open90_bore_clearance_mm"] > 0.0, (
                f"{tag} bore obstructed at 90 deg: {m['open90_bore_clearance_mm']:.1f} mm"
            )

            if h_key == "Medium":
                summary[part_id] = m
    return summary


def test_payload_decks_and_heights() -> None:
    """Verify deck node offsets, supported auto-sizing diameters, and height table match spec.md."""
    assert len(HEIGHT_SUBTYPES) == 7
    assert len(DECK_SUBTYPES) == 3
    for part_id, p in FAMILY_PARAMS.items():
        assert p.default_adapter_d in p.adapter_diameters
        assert p.max_payload_radius < p.r_bore, f"{part_id} max adapter exceeds collar bore"
        assert p.deck_node_z("FlatBulkhead") < p.deck_node_z("DeployRail") < p.deck_node_z("TrussPedestal")
        # Verify Short->ComicallyLong heights strictly increase
        heights = [p.total_height(k) for k in HEIGHT_ORDER]
        assert heights == sorted(heights) and len(set(heights)) == 7

    # Check exact RHF-37 spec values
    assert math.isclose(RHF37_PARAMS.total_height("Short"), 4.50, abs_tol=1e-6)
    assert math.isclose(RHF37_PARAMS.total_height("MedShort"), 6.00, abs_tol=1e-6)
    assert math.isclose(RHF37_PARAMS.total_height("Medium"), 7.50, abs_tol=1e-6)
    assert math.isclose(RHF37_PARAMS.total_height("MedLong"), 9.375, abs_tol=1e-6)
    assert math.isclose(RHF37_PARAMS.total_height("Long"), 11.25, abs_tol=1e-6)
    assert math.isclose(RHF37_PARAMS.total_height("ExtraLong"), 13.125, abs_tol=1e-6)
    assert math.isclose(RHF37_PARAMS.total_height("ComicallyLong"), 15.00, abs_tol=1e-6)
    assert math.isclose(RHF37_PARAMS.deck_node_z("TrussPedestal"), 0.60, abs_tol=1e-6)
    assert math.isclose(RHF37_PARAMS.deck_node_z("FlatBulkhead"), 0.1875, abs_tol=1e-6)
    assert math.isclose(RHF37_PARAMS.deck_node_z("DeployRail"), 0.525, abs_tol=1e-6)


def main() -> int:
    test_c1_ogive_continuity()
    test_parametric_petal_counts_and_symmetry()
    test_left_right_mirror_symmetry()
    test_monotonic_actuator_extension()
    summary = test_full_family_kinematics_and_clearances()
    test_payload_decks_and_heights()

    total_states = len(FAMILY_PARAMS) * len(HEIGHT_ORDER) * 91
    print(f"ALL RHF KINEMATICS TESTS PASSED ({len(FAMILY_PARAMS)} sizes x {len(HEIGHT_ORDER)} heights x 91 deg = {total_states:,} states)")
    for part_id, m in summary.items():
        p = FAMILY_PARAMS[part_id]
        print(
            f"  {p.name:22s} ({p.diameter:.2f}m, {p.petal_count}P, {p.hinge_knuckle_count}K) | "
            f"protr={m['hinge_protrusion_mm']:+.1f}mm | "
            f"drift={m['max_pin_drift_mm']:.4f}mm | "
            f"eng={m['min_rod_engagement_pct']:.1f}% | "
            f"res={m['min_stroke_reserve_mm']:.1f}mm | "
            f"pin_clr={m['min_hinge_pin_clearance_mm']:.1f}mm | "
            f"nbr_1deg=+{m['min_neighbor_open_gap_mm']:.2f}mm | "
            f"z_min=+{m['min_shell_z_mm']:.1f}mm | "
            f"90deg_bore=+{m['open90_bore_clearance_mm']:.1f}mm"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
