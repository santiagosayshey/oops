#!/usr/bin/env python3
"""Pure-Python rotary kinematics & clearance verification suite for OOPS `AF` Aero Flaps.

Run sandboxed via:
    .venv/bin/python mods/OOPS_Parts/flaps/test_kinematics.py
"""

from __future__ import annotations

import math
from pathlib import Path
import sys

_ROOT = Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from mods.OOPS_Parts.flaps.kinematics import (  # noqa: E402
    AF37_AFT,
    AF37_FWD,
    AF50_AFT,
    AF50_FWD,
    AF75_AFT,
    AF75_FWD,
    ALL_FLAP_SPECS,
    audit_flap_kinematics,
    blade_local_to_world_xy,
    plan_hinge_knuckles,
    shroud_bay_dorsal_radius,
    shroud_bay_windward_radius,
    shroud_closed_dome_radius,
    shroud_envelope_scale,
    shroud_wrap_bounds_deg,
)


def test_all_specs_zero_collisions_across_full_sweep() -> None:
    """Assert zero hull clash, zero windward cheek clash, and zero dorsal dome clash across 0..95 deg."""
    for spec in ALL_FLAP_SPECS:
        scale_k = spec.hull_diameter_m / 5.0
        for side in (-1, 1):
            rep = audit_flap_kinematics(spec, side=side)
            tag = f"{spec.tier_code}-{spec.role}({'R' if side == 1 else 'L'})"
            assert rep.min_blade_hull_clearance_m >= 0.08 * scale_k, (
                f"{tag}: blade approaches hull too closely ({rep.min_blade_hull_clearance_m*1000:.1f} mm "
                f"at {rep.worst_blade_hull_deg} deg)"
            )
            assert rep.min_cheek_radial_clearance_m >= 0.009 * max(0.85, scale_k), (
                f"{tag}: concentric cheek clearance violation ({rep.min_cheek_radial_clearance_m*1000:.1f} mm)"
            )
            assert rep.min_dorsal_collar_clearance_m >= 0.022 * scale_k, (
                f"{tag}: blade clips rounded dorsal fairing collar ({rep.min_dorsal_collar_clearance_m*1000:.1f} mm "
                f"at {rep.worst_dorsal_collar_deg} deg)"
            )


def test_chiral_mirror_exactness() -> None:
    for spec in (AF50_FWD, AF50_AFT):
        for deg in (0.0, 30.0, 45.0, 85.0):
            for s, n in ((0.0, 0.08), (1.0, -0.09), (spec.blade_span_m, 0.0)):
                xr, yr = blade_local_to_world_xy(spec, s, n, deg, side=1)
                xl, yl = blade_local_to_world_xy(spec, s, n, deg, side=-1)
                assert math.isclose(xl, -xr, abs_tol=1e-9)
                assert math.isclose(yl, yr, abs_tol=1e-9)


def test_organic_teardrop_shroud_fit_and_narrowing_footprint() -> None:
    for spec in ALL_FLAP_SPECS:
        r_hull = spec.hull_radius_m
        # Exact zero dome height at fore & aft tips and wrap edges
        assert math.isclose(shroud_envelope_scale(spec, spec.shroud_z_fore), 0.0, abs_tol=1e-9)
        assert math.isclose(shroud_envelope_scale(spec, spec.shroud_z_aft), 0.0, abs_tol=1e-9)
        assert math.isclose(shroud_envelope_scale(spec, 0.0), 1.0, abs_tol=1e-9)
        assert math.isclose(shroud_closed_dome_radius(spec, 0.0, 1.0), r_hull, abs_tol=1e-9)
        assert math.isclose(shroud_closed_dome_radius(spec, 1.0, 1.0), r_hull, abs_tol=1e-9)
        assert math.isclose(shroud_bay_windward_radius(spec, spec.wrap_windward_deg), r_hull, abs_tol=1e-9)
        assert math.isclose(shroud_bay_dorsal_radius(spec, spec.wrap_dorsal_deg), r_hull, abs_tol=1e-9)

        # True teardrop footprint: angular wrap strictly narrows along both fore & aft cones!
        w_bay = spec.wrap_dorsal_deg - spec.wrap_windward_deg
        tw_f, td_f = shroud_wrap_bounds_deg(spec, spec.bay_z_fore + 0.65 * spec.shroud_fore_cone_m)
        tw_a, td_a = shroud_wrap_bounds_deg(spec, spec.bay_z_aft - 0.65 * spec.shroud_aft_cone_m)
        assert (td_f - tw_f) < 0.85 * w_bay, f"{spec.tier_code}-{spec.role}: fore footprint does not narrow"
        assert (td_a - tw_a) < 0.70 * w_bay, f"{spec.tier_code}-{spec.role}: aft teardrop footprint does not narrow"


def test_af50_hero_balance_and_rotary_knuckles() -> None:
    assert math.isclose(AF50_AFT.planform_area_m2, 12.24, abs_tol=0.05)
    assert math.isclose(AF50_FWD.planform_area_m2, 6.355, abs_tol=0.05)
    ratio = AF50_AFT.planform_area_m2 / AF50_FWD.planform_area_m2
    assert 1.85 <= ratio <= 2.00

    for spec in ALL_FLAP_SPECS:
        knuckles = plan_hinge_knuckles(spec)
        blade_k = [k for k in knuckles if k.owner == "blade"]
        shroud_k = [k for k in knuckles if k.owner == "shroud"]
        assert len(blade_k) == spec.knuckle_count
        assert len(shroud_k) == spec.knuckle_count + 1
        for prev, curr in zip(knuckles, knuckles[1:]):
            assert curr.z0 - prev.z1 >= 0.005


def test_sibling_scale_ratios() -> None:
    assert math.isclose(AF37_AFT.planform_area_m2 / AF50_AFT.planform_area_m2, 0.75 ** 2, rel_tol=0.01)
    assert math.isclose(AF75_AFT.planform_area_m2 / AF50_AFT.planform_area_m2, 1.50 ** 2, rel_tol=0.01)
    assert math.isclose(AF37_FWD.planform_area_m2 / AF50_FWD.planform_area_m2, 0.75 ** 2, rel_tol=0.01)
    assert math.isclose(AF75_FWD.planform_area_m2 / AF50_FWD.planform_area_m2, 1.50 ** 2, rel_tol=0.01)


def main() -> None:
    test_all_specs_zero_collisions_across_full_sweep()
    test_chiral_mirror_exactness()
    test_organic_teardrop_shroud_fit_and_narrowing_footprint()
    test_af50_hero_balance_and_rotary_knuckles()
    test_sibling_scale_ratios()

    print("ALL ROTARY KINEMATICS & ROUNDED TEARDROP CLEARANCE ASSERTIONS PASSED (0..95 deg):")
    for spec in (AF50_FWD, AF50_AFT, AF37_FWD, AF37_AFT, AF75_FWD, AF75_AFT):
        rep = audit_flap_kinematics(spec, side=1)
        print(
            f"  {spec.tier_code.upper()}-{spec.role.upper()} ({spec.hull_diameter_m:.2f}m): "
            f"area={rep.planform_area_m2:5.2f} m^2 | "
            f"min_hull_clr={rep.min_blade_hull_clearance_m*1000:5.1f} mm (@{rep.worst_blade_hull_deg:4.0f} deg) | "
            f"cheek_clr={rep.min_cheek_radial_clearance_m*1000:4.1f} mm | "
            f"dorsal_dome_clr={rep.min_dorsal_collar_clearance_m*1000:5.1f} mm (@{rep.worst_dorsal_collar_deg:4.0f} deg)"
        )


if __name__ == "__main__":
    main()
