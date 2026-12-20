"""ALR-37 'Intrepid' (3.75 m) flagship heavy tier — geometry, kinematics & Cycles macro suite.

Distinct structural tier matching ``mods/OOPS_Parts/renders/spec_03_seven_size_family.jpg`` (3.75 m):
  - Double-flanged hollow isogrid space-frame ring (24 open X-truss outer/inner bays +
    top/bottom V-truss deck webs + oversized bolted lower Heim clevises).
  - Massive flush curved CNC tank-mount baseplates for ``CompactRimless`` (0.0 mm gap).
  - Oversized forged twin-yoke upper wrap-lugs with dual outboard rotary drive housings.
  - Twin-tube parallel articulated legs (merged cleanly into canonical ``upper_tube``,
    ``mid_sleeve``, ``inner_piston`` objects for zero-edit ``OOPS_Parts.dll`` compatibility):
      * Two parallel dark-anodized titanium upper barrels joined by forged twin hinge yoke
        and mid-span CNC bridge clamp plate.
      * Two parallel 16-rib corrugated stainless bellows sleeves with restrained amber-gold
        Kapton bands locked into a double-bore Crosshead Collar C with outboard Heim ears.
      * Two parallel mirror-chrome hydraulic piston rods converging into a forged twin-rod
        ankle yoke mated cleanly to the scaled ``#6 Heavy Square Outrigger`` footpad.
  - Reinforced heavy A-frame telescoping side struts with ribbed stiffening collars, heavy hex
    jam nuts, and oversized forged spherical titanium Heim rod-ends.

Usage:
  Offline kinematics & twin-tube clearance verification (sandboxed):
      .venv/bin/python mods/OOPS_Parts/blender/tiers/alr37.py --test

  Headless Blender 4.2 LTS 2x2 Cycles PBR macro render:
      /home/schau/.local/bin/blender --background --python-exit-code 1 \\
          --python mods/OOPS_Parts/blender/tiers/alr37.py
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
from typing import Any

# Ensure workspace root is importable when invoked directly by python or blender --python
_WORKSPACE_ROOT = Path(__file__).resolve().parents[4]
if str(_WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(_WORKSPACE_ROOT))

from mods.OOPS_Parts.blender.kinematics import (
    ALRParams,
    LegKinematics,
    Vec3,
    solve_leg,
    with_leg_count,
)
from mods.OOPS_Parts.blender.tiers.common import (
    HAS_BLENDER,
    TierGeometryHooks,
    TierSpec,
    finalize_mesh,
    render_tier_macro_suite,
    verify_tier_kinematics,
)

if HAS_BLENDER:
    import bmesh  # type: ignore[import-not-found]
    import bpy  # type: ignore[import-not-found]
    from mathutils import Matrix, Vector  # type: ignore[import-not-found]

    from mods.OOPS_Parts.blender.alr_builder import (
        _add_barrel_socket_screws,
        _add_box,
        _add_chamfered_cylinder,
        _add_clevis_lug_at,
        _add_curved_plate,
        _add_cylinder,
        _add_extruded_xz_polygon,
        _add_radial_socket_bolt,
        _add_revolved_profile,
        _add_socket_bolt,
        _add_sphere,
    )


# ---------------------------------------------------------------------------
# Parametric Engineering Constants (Pure Python — Zero bpy Dependency)
# ---------------------------------------------------------------------------

# Ring radial & flange envelope (shared between geometry builders and clearance verifier)
RING_R_IN = 1.655        # Hollow engine bore (r_tank - 0.220 m)
RING_R_OUT = 1.945       # Outer machined flange rim (+70 mm proud of 3.75 m tank skirt)
RING_FLANGE_T = 0.035    # Top and bottom machined flange thickness
RING_NUM_BAYS = 24       # 15 deg per bay -> divides 3, 4, and 6 leg counts evenly

# Twin-tube parallel leg cross-section geometry (all in leg-local coordinates)
Y_TWIN = 0.082           # +/-Y centerline offset of each parallel tube
R_UPPER_TUBE = 0.042     # Outer radius of each dark-Ti upper barrel
R_MID_BARREL = 0.052     # Outer radius of each sliding dark-Ti mid barrel
R_BELLOWS_CREST = 0.060  # Crest radius of each corrugated stainless bellows sleeve
R_COLLAR_BOSS = 0.064    # Radius of twin circular bosses on Crosshead Collar C
R_PISTON_ROD = 0.031     # Radius of each mirror-chrome hydraulic piston rod
R_BRACE_OUTER = 0.0285   # Outer radius of heavy A-frame telescoping barrel
R_BRACE_INNER = 0.0190   # Radius of heavy A-frame chrome inner rod

ALR37_PARAMS = ALRParams(
    name="ALR-37 'Intrepid'",
    part_id="oops-alr-375",
    diameter=3.75,
    flange_h=0.190,
    flange_z_min=-0.025,
    flange_z_max=+0.165,
    z_brace=+0.080,
    wrap_lug_h=0.450,
    anchor_a_radial_offset=0.085,   # R_a = 1.960 m
    anchor_b_radial_offset=0.110,   # R_b = 1.985 m (+40 mm proud of RING_R_OUT = 1.945 m)
    brace_az_deg=24.0,
    num_legs=4,
    leg_azimuths_deg=(45.0, 135.0, 225.0, 315.0),
    # 2-stage twin-tube actuator (stowed centerline at R = 1.875 + 0.085 + 0.075 = 2.035 m)
    clevis_axis_offset=0.075,
    l_main_min=1.60,
    l_main_ext=2.65,                # Wide span = 8.43 m, Nominal = 7.56 m, Steep = 6.44 m
    upper_tube_start=0.10,
    upper_tube_end=1.18,
    collar_s_min=0.92,
    collar_s_ext=1.66,
    mid_sleeve_up=0.76,
    mid_sleeve_down=0.17,
    collar_ear_y=0.192,             # Clears twin bellows outer edge (0.082 + 0.060 = 0.142 m) by +50 mm
    collar_ear_n=0.020,
    inner_rod_length=1.42,          # 1.35x stroke stays +232 mm engaged; 0.70x & stowed never bottom out
    max_stroke_m=1.05,
    # Reinforced heavy A-frame side struts
    brace_clevis_end=0.075,
    brace_outer_len=1.06,
    brace_inner_len=1.06,
    # Scaled #6 Heavy Square Outrigger footpad
    footpad_ankle_h=0.105,
    footpad_radius=0.34,
    steep_splay_deg=30.0,
    nominal_splay_deg=45.0,
    wide_splay_deg=60.0,
    # Reference heavy lander tank + Rhino/Neptune-class vacuum bell
    ref_tank_h=2.85,
    ref_nozzle_z=-0.95,
)

ALR37_DESCRIPTION = (
    "Engineered for landing an entire orbital station core or nuclear base module on Duna at "
    "15 m/s without turning the regolith into a trampoline. Features twin parallel hydraulic "
    "pistons per leg—mostly because a single piston looked visibly nervous under a 60-ton "
    "payload—mounted to a double-flanged isogrid space-frame ring built to outlive the planet "
    "beneath it. Zero spring suspension, zero pogo bounce, and zero apologies to the launch fairing."
)

ALR37_SPEC = TierSpec(
    key="alr37",
    part_id="oops-alr-375",
    vab_title="ALR-37 'Intrepid' Articulated Landing Ring",
    short_name="ALR-37 'Intrepid'",
    subtitle="3.75m ISOGRID RING | TWIN-TUBE LEGS | #6 HEAVY SQUARE",
    params=ALR37_PARAMS,
    detail_scale=1.35,
    default_footpad="Footpad_6_Square",
    mass=1.25,
    cost=5400,
    entry_cost=19500,
    crash_tolerance=15.0,
    tech_required="heavyLanding",
    bulkhead_profile="size3",
    description=ALR37_DESCRIPTION,
)


# ---------------------------------------------------------------------------
# Pure-Python Twin-Tube, Flange & Ankle Clearance Verification
# ---------------------------------------------------------------------------


def _dot3(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _sub3(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _add3(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _scale3(a: Vec3, s: float) -> Vec3:
    return (a[0] * s, a[1] * s, a[2] * s)


def _norm3(a: Vec3) -> float:
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def _check_twin_tube_and_ring_clearances(base_params: ALRParams) -> dict[str, float]:
    """Verify brace-to-twin-bellows, brace-to-isogrid-ring, and twin-barrel clearances (3/4/6 legs)."""
    min_brace_to_bellows = float("inf")
    min_brace_to_flange = float("inf")
    min_brace_ear_margin = base_params.collar_ear_y - (Y_TWIN + R_BELLOWS_CREST)
    twin_bellows_gap = 2.0 * (Y_TWIN - R_BELLOWS_CREST)
    twin_barrel_gap = 2.0 * (Y_TWIN - R_UPPER_TUBE)

    assert twin_bellows_gap >= 0.030, f"Twin bellows inner gap {twin_bellows_gap*1000:.1f} mm < 30 mm"
    assert min_brace_ear_margin >= 0.035, (
        f"Collar ear Y margin {min_brace_ear_margin*1000:.1f} mm < 35 mm"
    )
    # Verify stowed mid-sleeve upper bridge clears upper-tube yoke clamp cleanly (zero telescoping interference)
    mid_top_stowed = base_params.collar_s_min - base_params.mid_sleeve_up
    upper_clamp_z_max = base_params.upper_tube_start + 0.044
    stowed_clamp_clear = mid_top_stowed - upper_clamp_z_max
    assert stowed_clamp_clear >= 0.012, (
        f"Stowed mid-sleeve clips upper yoke clamp: {stowed_clamp_clear*1000:.1f} mm < 12 mm"
    )

    for n_legs in (3, 4, 6):
        p = with_leg_count(base_params, n_legs)
        for frame in range(0, 101):
            st = solve_leg(frame, p)
            b1 = st.anchor_b1
            c1 = st.collar_c1
            seg = _sub3(c1, b1)
            seg_len = _norm3(seg)

            # Sample 41 stations along brace B1 -> C1
            for i in range(41):
                t = i / 40.0
                pt = _add3(b1, _scale3(seg, t))
                dist_from_b1 = t * seg_len
                # Brace radius at this station (outer barrel near B1, chrome inner rod near C1)
                if dist_from_b1 <= p.brace_clevis_end + p.brace_outer_len:
                    r_brace_here = R_BRACE_OUTER
                else:
                    r_brace_here = R_BRACE_INNER

                # 1. Distance to +Y twin tube axis along leg_dir passing through leg_origin + (0, +Y_TWIN, 0)
                tube_origin = _add3(st.leg_origin, (0.0, +Y_TWIN, 0.0))
                rel = _sub3(pt, tube_origin)
                s_proj = _dot3(rel, st.leg_dir)
                if p.upper_tube_start <= s_proj <= st.l_main:
                    closest = _add3(tube_origin, _scale3(st.leg_dir, s_proj))
                    d_axis = _norm3(_sub3(pt, closest))
                    # Envelope radius along the +Y parallel tube at station s_proj
                    mid_top = st.s_collar - p.mid_sleeve_up
                    mid_bot = st.s_collar + p.mid_sleeve_down
                    if abs(s_proj - st.s_collar) <= 0.082:
                        # Crosshead collar zone (skip the final 45 mm at Heim eye C1 itself)
                        if (1.0 - t) * seg_len < 0.060:
                            continue
                        r_tube_here = R_COLLAR_BOSS
                    elif mid_top <= s_proj <= mid_bot:
                        r_tube_here = R_BELLOWS_CREST
                    elif s_proj <= p.upper_tube_end:
                        r_tube_here = R_UPPER_TUBE
                    else:
                        r_tube_here = R_PISTON_ROD
                    clear_tube = d_axis - r_tube_here - r_brace_here
                    min_brace_to_bellows = min(min_brace_to_bellows, clear_tube)

                # 2. Radial clearance past SlimFlange outer rim (RING_R_OUT) when within flange Z band
                if p.flange_z_min - 0.020 <= pt[2] <= p.flange_z_max + 0.025 and dist_from_b1 >= 0.040:
                    r_pt = math.hypot(pt[0], pt[1])
                    clear_ring = r_pt - RING_R_OUT - r_brace_here
                    min_brace_to_flange = min(min_brace_to_flange, clear_ring)

    assert min_brace_to_bellows >= 0.010, (
        f"Brace clips/crowds twin barrel/bellows: min clearance {min_brace_to_bellows*1000:.2f} mm < 10 mm"
    )
    assert min_brace_to_flange >= 0.005, (
        f"Brace clips SlimFlange rim: min clearance {min_brace_to_flange*1000:.2f} mm < 5 mm"
    )

    return {
        "twin_barrel_gap_m": twin_barrel_gap,
        "twin_bellows_gap_m": twin_bellows_gap,
        "collar_ear_y_margin_m": min_brace_ear_margin,
        "min_brace_to_bellows_clear_m": min_brace_to_bellows,
        "min_brace_to_flange_clear_m": min_brace_to_flange,
    }


def verify() -> dict[str, Any]:
    """Run full pure-Python kinematics and ALR-37 twin-tube/isogrid clearance verification."""
    res = verify_tier_kinematics(
        ALR37_PARAMS,
        min_wall_clear_m=0.025,
        min_clevis_gap_m=0.10,
        min_rod_overlap_m=0.10,
        min_nozzle_clear_m=0.05,
        target_span_range=(7.7, 8.6),
        leg_counts=(3, 4, 6),
    )
    extra = _check_twin_tube_and_ring_clearances(ALR37_PARAMS)
    res["alr37_twin_clearances"] = extra
    return res


# ---------------------------------------------------------------------------
# Blender 4.2 Procedural Geometry Builders (ALR-37 'Intrepid' Signature Hardware)
# ---------------------------------------------------------------------------


def _add_strut_between(
    bm: Any,
    p0: Any,
    p1: Any,
    width_t: float,
    depth_r: float,
    *,
    up_hint: Any = None,
    bevel: float = 0.0022,
    mat_idx: int = 0,
) -> None:
    """Add a chamfered rectangular structural truss strut spanning ``p0 -> p1``."""
    v0 = Vector(p0)
    v1 = Vector(p1)
    delta = v1 - v0
    length = delta.length
    if length < 1e-5:
        return
    ez = delta / length
    mid = 0.5 * (v0 + v1)

    if up_hint is not None:
        hint = Vector(up_hint).normalized()
    else:
        # Default radial outward hint at midpoint
        rad = Vector((mid.x, mid.y, 0.0))
        hint = rad.normalized() if rad.length > 1e-5 else Vector((0.0, 0.0, 1.0))

    if abs(ez.dot(hint)) > 0.96:
        hint = Vector((0.0, 0.0, 1.0)) if abs(ez.z) < 0.9 else Vector((1.0, 0.0, 0.0))

    ey = ez.cross(hint).normalized()
    ex = ey.cross(ez).normalized()
    rot_m = Matrix((ex, ey, ez)).transposed().to_4x4()
    _add_box(
        bm,
        (depth_r, width_t, length + 0.004),
        (mid.x, mid.y, mid.z),
        rot_mat=rot_m,
        bevel=bevel,
        bevel_segments=1,
        mat_idx=mat_idx,
    )


def _build_slim_flange(p: ALRParams, mats: dict[str, Any]) -> list[Any]:
    """Double-flanged hollow isogrid space-frame ring (24 X-truss bays + oversized B1/B2 clevises)."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Alum_CNC"],      # 0 (machined upper/lower flanges, stanchions, X/V truss webs)
        mats["Mat_Steel_Brushed"], # 1 (recessed socket-head bolts)
        mats["Mat_Ti_HeatTint"],   # 2 (oversized bolted lower Heim clevis assemblies)
        mats["Mat_MoS2_Pin"],      # 3 (MoS2 hinge pins)
        mats["Mat_Ti_Dark"],       # 4 (recessed shadow liner, flange accents, bolt counterbores)
        mats["Mat_Ti_Mid"],        # 5 (machined diagonal truss web accents & gusset plates)
    ]

    r_in = RING_R_IN
    r_out = RING_R_OUT
    r_tank = p.radius
    z_lo = p.flange_z_min        # -0.025 m
    z_hi = p.flange_z_max        # +0.165 m
    z_lo_top = z_lo + RING_FLANGE_T   # +0.010 m
    z_hi_bot = z_hi - RING_FLANGE_T   # +0.130 m

    # 1. Upper & lower machined structural flanges (concentric outer + inner ring rails so
    #    the top/bottom decks stay genuinely hollow for V-truss isogrid cutouts!)
    rail_w_out = 0.068  # spans r = 1.877..1.945 m (proud outside tank skirt)
    rail_w_in = 0.056   # spans r = 1.655..1.711 m (inner bore structural rail)

    for z0, z1 in ((z_lo, z_lo_top), (z_hi_bot, z_hi)):
        ch = 0.006
        # Outer machined ring flange rail
        _add_revolved_profile(
            bm,
            [
                (r_out - rail_w_out, z1),
                (r_out - ch, z1),
                (r_out, z1 - ch),
                (r_out, z0 + ch),
                (r_out - ch, z0),
                (r_out - rail_w_out, z0),
            ],
            segments=96,
            closed_loop=True,
            mat_idx=0,
        )
        # Inner bore machined ring flange rail
        _add_revolved_profile(
            bm,
            [
                (r_in + ch, z1),
                (r_in + rail_w_in, z1),
                (r_in + rail_w_in, z0),
                (r_in + ch, z0),
                (r_in, z0 + ch),
                (r_in, z1 - ch),
            ],
            segments=96,
            closed_loop=True,
            mat_idx=0,
        )
        # Subtle recessed dark-Ti machined trim groove along outer edge of each flange
        z_mid_f = 0.5 * (z0 + z1)
        _add_revolved_profile(
            bm,
            [
                (r_out - 0.003, z_mid_f - 0.0045),
                (r_out + 0.0018, z_mid_f - 0.0032),
                (r_out + 0.0018, z_mid_f + 0.0032),
                (r_out - 0.003, z_mid_f + 0.0045),
            ],
            segments=96,
            closed_loop=True,
            mat_idx=4,
        )

    # 2. Recessed dark-titanium thermal/structural shadow drum hugging R_tank + 3 mm
    #    Sits 58 mm recessed behind RING_R_OUT so outer X-truss bays pop with crisp 3D depth!
    _add_revolved_profile(
        bm,
        [
            (r_tank + 0.003, z_hi_bot + 0.004),
            (r_tank + 0.012, z_hi_bot + 0.004),
            (r_tank + 0.012, z_lo_top - 0.004),
            (r_tank + 0.003, z_lo_top - 0.004),
        ],
        segments=96,
        closed_loop=True,
        mat_idx=4,
    )

    # 3. 24 open circumferential isogrid truss bays (15 deg per bay)
    #    - Outer face: vertical box stanchions + bold crossing X-truss diagonal webs
    #    - Inner bore face: vertical stanchions + crossing X-truss webs
    #    - Top & bottom deck planes: radial cross-beams + diagonal V-isogrid struts
    r_truss_out = r_out - 0.019  # 1.926 m (flush with outer flange recess)
    r_truss_in = r_in + 0.018    # 1.673 m
    r_deck_in = r_in + rail_w_in - 0.008
    r_deck_out = r_out - rail_w_out + 0.008

    z_bay_bot = z_lo_top - 0.004
    z_bay_top = z_hi_bot + 0.004
    bay_h = z_bay_top - z_bay_bot
    z_bay_mid = 0.5 * (z_bay_bot + z_bay_top)

    for i in range(RING_NUM_BAYS):
        a0 = (2.0 * math.pi * i) / RING_NUM_BAYS
        a1 = (2.0 * math.pi * (i + 1)) / RING_NUM_BAYS
        a_mid = 0.5 * (a0 + a1)
        c0, s0 = math.cos(a0), math.sin(a0)
        c1, s1 = math.cos(a1), math.sin(a1)
        cm, sm = math.cos(a_mid), math.sin(a_mid)
        rot0 = Matrix.Rotation(a0, 4, "Z")

        # Vertical outer stanchion column at bay boundary a0 (r = 1.894..1.942)
        _add_box(
            bm,
            (0.048, 0.038, bay_h + 0.008),
            (1.918 * c0, 1.918 * s0, z_bay_mid),
            rot_mat=rot0,
            bevel=0.0032,
            bevel_segments=1,
            mat_idx=0,
        )
        # Vertical inner-bore stanchion column at a0
        _add_box(
            bm,
            (0.040, 0.032, bay_h + 0.008),
            (1.676 * c0, 1.676 * s0, z_bay_mid),
            rot_mat=rot0,
            bevel=0.0028,
            bevel_segments=1,
            mat_idx=0,
        )

        # Outer bay bold crossing X-diagonal isogrid truss webs (a0..a1)
        # Inset slightly from stanchion centers so joints meet cleanly at bay corners
        da_in = math.radians(1.1)
        ca_l, sa_l = math.cos(a0 + da_in), math.sin(a0 + da_in)
        ca_r, sa_r = math.cos(a1 - da_in), math.sin(a1 - da_in)
        out_hint = Vector((cm, sm, 0.0))

        p_bl = (r_truss_out * ca_l, r_truss_out * sa_l, z_bay_bot + 0.003)
        p_tr = (r_truss_out * ca_r, r_truss_out * sa_r, z_bay_top - 0.003)
        p_tl = (r_truss_out * ca_l, r_truss_out * sa_l, z_bay_top - 0.003)
        p_br = (r_truss_out * ca_r, r_truss_out * sa_r, z_bay_bot + 0.003)

        _add_strut_between(bm, p_bl, p_tr, width_t=0.026, depth_r=0.030, up_hint=out_hint, bevel=0.0024, mat_idx=0)
        _add_strut_between(bm, p_tl, p_br, width_t=0.026, depth_r=0.026, up_hint=out_hint, bevel=0.0022, mat_idx=5)

        # Central gusset node boss where X-webs cross in each outer bay + flush rivet bolt
        rot_m = Matrix.Rotation(a_mid, 4, "Z")
        _add_box(
            bm,
            (0.034, 0.044, 0.042),
            (r_truss_out * cm, r_truss_out * sm, z_bay_mid),
            rot_mat=rot_m,
            bevel=0.0030,
            bevel_segments=1,
            mat_idx=0,
        )
        _add_radial_socket_bolt(
            bm,
            r_truss_out + 0.0165,
            a_mid,
            z_bay_mid,
            bolt_r=0.0072,
            bolt_h=0.0040,
            mat_bolt=1,
            mat_recess=4,
        )

        # Inner bore bay crossing X-diagonal truss webs (visible in VAB / from below)
        pi_bl = (r_truss_in * ca_l, r_truss_in * sa_l, z_bay_bot + 0.003)
        pi_tr = (r_truss_in * ca_r, r_truss_in * sa_r, z_bay_top - 0.003)
        pi_tl = (r_truss_in * ca_l, r_truss_in * sa_l, z_bay_top - 0.003)
        pi_br = (r_truss_in * ca_r, r_truss_in * sa_r, z_bay_bot + 0.003)
        _add_strut_between(bm, pi_bl, pi_tr, width_t=0.022, depth_r=0.026, up_hint=out_hint, bevel=0.0020, mat_idx=0)
        _add_strut_between(bm, pi_tl, pi_br, width_t=0.022, depth_r=0.022, up_hint=out_hint, bevel=0.0020, mat_idx=5)

        # Top & bottom deck radial cross-ribs + alternating V-isogrid diagonal webs (r_in..r_out)
        r_rib_mid = 0.5 * (r_deck_in + r_deck_out)
        r_rib_len = r_deck_out - r_deck_in + 0.014
        for z_d in (z_lo + 0.0175, z_hi - 0.0175):
            _add_box(
                bm,
                (r_rib_len, 0.028, 0.026),
                (r_rib_mid * c0, r_rib_mid * s0, z_d),
                rot_mat=rot0,
                bevel=0.0024,
                mat_idx=0,
            )
            # V-truss diagonal across each bay on top & bottom deck
            d_p0 = (r_deck_in * c0, r_deck_in * s0, z_d)
            d_pm = (r_deck_out * cm, r_deck_out * sm, z_d)
            d_p1 = (r_deck_in * c1, r_deck_in * s1, z_d)
            _add_strut_between(
                bm, d_p0, d_pm, width_t=0.022, depth_r=0.022, up_hint=Vector((0.0, 0.0, 1.0)), bevel=0.0020, mat_idx=5
            )
            _add_strut_between(
                bm, d_pm, d_p1, width_t=0.022, depth_r=0.022, up_hint=Vector((0.0, 0.0, 1.0)), bevel=0.0020, mat_idx=5
            )

        # Recessed socket-head fasteners along outer top & bottom flange crowns + outer rim faces
        for az_b in (a0, a_mid):
            cb, sb = math.cos(az_b), math.sin(az_b)
            _add_socket_bolt(
                bm,
                ((r_out - 0.028) * cb, (r_out - 0.028) * sb, z_hi),
                (0.0, 0.0, 1.0),
                bolt_r=0.0095,
                bolt_h=0.0055,
                mat_bolt=1,
                mat_recess=4,
            )
        _add_radial_socket_bolt(
            bm, r_out - 0.001, a0, z_hi - 0.0175, bolt_r=0.0085, bolt_h=0.0048, mat_bolt=1, mat_recess=4
        )
        _add_radial_socket_bolt(
            bm, r_out - 0.001, a0, z_lo + 0.0175, bolt_r=0.0085, bolt_h=0.0048, mat_bolt=1, mat_recess=4
        )

    # 4. Oversized bolted lower brace clevises at exact B1/B2 (R_b = 1.985 m, Z = +0.080 m)
    for az_deg in p.leg_azimuths_deg:
        for sign in (-1.0, 1.0):
            b_az = math.radians(az_deg + sign * p.brace_az_deg)
            ca, sa = math.cos(b_az), math.sin(b_az)
            r_dir = Vector((ca, sa, 0.0))
            b_pt = Vector((p.r_b * ca, p.r_b * sa, p.z_brace))

            # Heavy curved mounting boss clamping onto upper & lower ring flanges
            _add_curved_plate(
                bm,
                r_out - 0.032,
                r_out + 0.018,
                z_lo + 0.006,
                z_hi - 0.006,
                b_az,
                math.radians(2.8),
                arc_segments=10,
                bevel_edge=0.0028,
                mat_idx=2,
            )
            for d_az in (-2.05, +2.05):
                for bz in (z_lo + 0.026, z_hi - 0.026):
                    _add_radial_socket_bolt(
                        bm,
                        r_out + 0.0175,
                        b_az + math.radians(d_az),
                        bz,
                        bolt_r=0.0090,
                        bolt_h=0.0052,
                        mat_bolt=1,
                        mat_recess=4,
                    )

            # Oversized forged twin-cheek Heim clevis + MoS2 pin at exact B1/B2
            _add_clevis_lug_at(
                bm,
                b_pt,
                r_dir,
                cheek_gap=0.052,
                cheek_thick=0.021,
                cheek_depth=0.096,
                cheek_height=0.092,
                pin_radius=0.0165,
                mat_body=2,
                mat_pin=3,
                mat_collar=4,
            )

    return [finalize_mesh("ALR37_SlimFlange", bm, m_list)]


def _build_compact_pads(p: ALRParams, mats: dict[str, Any]) -> list[Any]:
    """Massive curved flush CNC tank-mount baseplates (R=1.875 m, 0.0 mm gap) for CompactRimless."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Alum_CNC"],      # 0 (flush curved CNC baseplates)
        mats["Mat_Steel_Brushed"], # 1 (perimeter hex/socket bolts)
        mats["Mat_Ti_HeatTint"],   # 2 (heavy gusseted backing spines & lower clevises)
        mats["Mat_MoS2_Pin"],      # 3 (MoS2 hinge pins)
        mats["Mat_Ti_Dark"],       # 4 (counterbore recesses & pin collars)
    ]

    for az_deg in p.leg_azimuths_deg:
        for sign in (-1.0, 1.0):
            b_az = math.radians(az_deg + sign * p.brace_az_deg)
            ca, sa = math.cos(b_az), math.sin(b_az)
            r_dir = Vector((ca, sa, 0.0))
            rot_z = Matrix.Rotation(b_az, 4, "Z")

            # Massive flush curved CNC baseplate hugging R=1.875 m (Z=+0.015..+0.195 m, 0.0 mm gap)
            _add_curved_plate(
                bm,
                p.radius - 0.055,
                p.radius + 0.022,
                +0.015,
                +0.195,
                b_az,
                math.radians(3.8),
                arc_segments=14,
                bevel_edge=0.0030,
                mat_idx=0,
            )
            # Stepped central CNC mounting boss
            _add_curved_plate(
                bm,
                p.radius + 0.018,
                p.radius + 0.032,
                +0.028,
                +0.180,
                b_az,
                math.radians(2.3),
                arc_segments=10,
                bevel_edge=0.0024,
                mat_idx=0,
            )

            # 6 large perimeter socket bolts anchoring pad to tank wall
            for d_az in (-3.0, +3.0):
                for bz in (+0.042, +0.105, +0.168):
                    _add_radial_socket_bolt(
                        bm,
                        p.radius + 0.0215,
                        b_az + math.radians(d_az),
                        bz,
                        bolt_r=0.0105,
                        bolt_h=0.0058,
                        mat_bolt=1,
                        mat_recess=4,
                    )

            # Heavy gusseted forged backing spine projecting cleanly out to R_b = 1.985 m
            spine_xz = [
                (p.radius - 0.020, +0.026),
                (p.r_b - 0.038, +0.034),
                (p.r_b - 0.038, +0.130),
                (p.radius + 0.030, +0.174),
                (p.radius - 0.020, +0.174),
            ]
            _add_extruded_xz_polygon(
                bm,
                spine_xz,
                -0.044,
                +0.044,
                matrix=rot_z,
                bevel=0.0040,
                bevel_segments=2,
                mat_idx=2,
            )

            # Oversized forged twin-cheek clevis at exact B1/B2
            b_pt = Vector((p.r_b * ca, p.r_b * sa, p.z_brace))
            _add_clevis_lug_at(
                bm,
                b_pt,
                r_dir,
                cheek_gap=0.052,
                cheek_thick=0.021,
                cheek_depth=0.092,
                cheek_height=0.090,
                pin_radius=0.0165,
                mat_body=2,
                mat_pin=3,
                mat_collar=4,
            )

        # Heavy curved lower continuation pad directly beneath each upper wrap-lug
        u_az = math.radians(az_deg)
        _add_curved_plate(
            bm,
            p.radius - 0.055,
            p.radius + 0.034,
            +0.015,
            +0.215,
            u_az,
            math.radians(6.2),
            arc_segments=16,
            bevel_edge=0.0030,
            mat_idx=0,
        )
        for d_az in (-4.8, -2.4, +2.4, +4.8):
            _add_radial_socket_bolt(
                bm,
                p.radius + 0.0335,
                u_az + math.radians(d_az),
                +0.068,
                bolt_r=0.0105,
                bolt_h=0.0058,
                mat_bolt=1,
                mat_recess=4,
            )

    return [finalize_mesh("ALR37_CompactRimless", bm, m_list)]


def _build_upper_wrap_lugs(p: ALRParams, mats: dict[str, Any]) -> list[Any]:
    """Oversized forged twin-yoke upper wrap-lugs hugging 3.75 m skirt with dual rotary drives."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Alum_CNC"],      # 0 (contoured CNC wrap saddle & gusset webs)
        mats["Mat_Steel_Brushed"], # 1 (large structural socket bolts)
        mats["Mat_Ti_Dark"],       # 2 (forged twin hinge cheeks & drive housings)
        mats["Mat_MoS2_Pin"],      # 3 (massive MoS2 through-pin)
        mats["Mat_Ti_Mid"],        # 4 (central shear web & drive accent caps)
    ]

    for az_deg in p.leg_azimuths_deg:
        az = math.radians(az_deg)
        ca, sa = math.cos(az), math.sin(az)
        r_dir = Vector((ca, sa, 0.0))
        tan_dir = Vector((-sa, ca, 0.0))
        up = Vector((0.0, 0.0, 1.0))
        rot_z = Matrix.Rotation(az, 4, "Z")

        # 1. Wide heavy contoured CNC wrap-saddle hugging R=1.875 m (0.0 mm gap)
        _add_curved_plate(
            bm,
            p.radius - 0.015,
            p.radius + 0.038,
            +0.130,
            p.wrap_lug_h + 0.165,
            az,
            math.radians(6.6),
            arc_segments=16,
            bevel_edge=0.0032,
            mat_idx=0,
        )
        # Stepped central load-spreader spine across the wrap-saddle
        _add_curved_plate(
            bm,
            p.radius + 0.032,
            p.radius + 0.052,
            +0.155,
            p.wrap_lug_h + 0.135,
            az,
            math.radians(4.8),
            arc_segments=12,
            bevel_edge=0.0028,
            mat_idx=4,
        )

        # 8 oversized structural socket bolts along saddle flanks (4 per side)
        for d_az in (-5.4, +5.4):
            for bz in (0.185, 0.305, 0.425, 0.545):
                _add_radial_socket_bolt(
                    bm,
                    p.radius + 0.0375,
                    az + math.radians(d_az),
                    bz,
                    bolt_r=0.0110,
                    bolt_h=0.0062,
                    mat_bolt=1,
                    mat_recess=2,
                )

        # 2. Paired triangulated lower load-transfer gussets tying the wide hinge cheeks into the skirt
        gusset_xz = [
            (p.radius + 0.015, +0.160),
            (p.r_a + 0.036, p.wrap_lug_h - 0.052),
            (p.r_a + 0.036, p.wrap_lug_h + 0.052),
            (p.radius + 0.035, p.wrap_lug_h + 0.125),
            (p.radius + 0.015, p.wrap_lug_h + 0.125),
        ]
        # Twin wide outboard forged hinge cheeks cradling the twin-barrel upper yoke (+/-0.106 m)
        cheek_gap = 0.220
        cheek_thick = 0.032
        for sign in (-1.0, 1.0):
            y_c = sign * (0.5 * cheek_gap + 0.5 * cheek_thick)  # +/-0.126 m
            _add_extruded_xz_polygon(
                bm,
                gusset_xz,
                y_c - 0.5 * cheek_thick,
                y_c + 0.5 * cheek_thick,
                matrix=rot_z,
                bevel=0.0045,
                bevel_segments=2,
                mat_idx=2,
            )

        # 3. Massive MoS2 through-pin spanning Anchor A (R_a = 1.960 m, Z = 0.450 m)
        a_pt = Vector((p.r_a * ca, p.r_a * sa, p.wrap_lug_h))
        act_rot = Matrix((up, r_dir, tan_dir)).transposed().to_4x4()
        xf_pin = Matrix.Translation(a_pt) @ act_rot
        pin_half = 0.5 * cheek_gap + cheek_thick + 0.018
        _add_chamfered_cylinder(
            bm, 0.025, -pin_half, +pin_half, chamfer=0.003, segments=28, matrix=xf_pin, mat_idx=3
        )

        # 4. Twin external brushless rotary drive housings flanking BOTH +/-tan cheeks
        for sign in (-1.0, 1.0):
            y_face = sign * (0.5 * cheek_gap + cheek_thick)
            drum_origin = a_pt + tan_dir * y_face
            dir_tan = tan_dir * sign
            # Align local +Z along outward drive axis (+tan or -tan)
            d_rot = Matrix((up, r_dir * sign, dir_tan)).transposed().to_4x4()
            xf_d = Matrix.Translation(drum_origin) @ d_rot
            _add_chamfered_cylinder(bm, 0.060, -0.004, 0.068, chamfer=0.005, segments=32, matrix=xf_d, mat_idx=2)
            _add_chamfered_cylinder(bm, 0.050, 0.065, 0.086, chamfer=0.004, segments=32, matrix=xf_d, mat_idx=0)
            _add_chamfered_cylinder(bm, 0.028, 0.084, 0.094, chamfer=0.0025, segments=24, matrix=xf_d, mat_idx=4)
            # 6 recessed socket screws on each rotary drive end-cap
            for k in range(6):
                a_cap = math.radians(30.0 + 60.0 * k)
                lb = Vector((0.036 * math.cos(a_cap), 0.036 * math.sin(a_cap), 0.086))
                _add_socket_bolt(
                    bm,
                    xf_d @ lb,
                    dir_tan,
                    bolt_r=0.0050,
                    bolt_h=0.0032,
                    mat_bolt=1,
                    mat_recess=2,
                )

        # 5. Recessed horizontal stiffener web between the twin hinge cheeks (behind hinge swing clearance)
        _add_box(
            bm,
            (0.052, cheek_gap + 0.012, 0.095),
            ((p.radius + 0.054) * ca, (p.radius + 0.054) * sa, p.wrap_lug_h - 0.145),
            rot_mat=rot_z,
            bevel=0.0040,
            bevel_segments=2,
            mat_idx=0,
        )

    return [finalize_mesh("ALR37_UpperWrapLugs", bm, m_list)]


def _build_upper_tube_mesh(name: str, p: ALRParams, mats: dict[str, Any]) -> Any:
    """Twin parallel dark-Ti structural upper barrels + forged twin cross-yoke + mid-span bridge clamp."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Ti_Dark"],       # 0 (twin parallel anodized Ti barrels)
        mats["Mat_Alum_CNC"],      # 1 (forged twin cross-yoke, upper yoke clamp, mid-span bridge)
        mats["Mat_Steel_Brushed"], # 2 (recessed fasteners & lower stainless guide bushings)
        mats["Mat_MoS2_Pin"],      # 3 (upper hinge cross-pin sleeve)
        mats["Mat_Ti_Mid"],        # 4 (machined stiffening collars & bridge recesses)
    ]
    e = p.clevis_axis_offset  # 0.075 m
    pin_rot = Matrix.Rotation(math.radians(90.0), 4, "X")

    # 1. Wide forged twin-barrel upper hinge cross-yoke centered on Anchor A (0, 0, 0)
    # Fits cleanly inside wrap-lug cheek_gap = 0.220 m (spans y in [-0.106, +0.106 m])
    _add_chamfered_cylinder(bm, 0.044, -0.105, +0.105, chamfer=0.005, segments=32, matrix=pin_rot, mat_idx=1)
    _add_chamfered_cylinder(bm, 0.029, -0.109, +0.109, chamfer=0.0025, segments=28, matrix=pin_rot, mat_idx=3)

    # Twin angled forged gooseneck shoulders sweeping from (0, +/-Y_TWIN, 0) -> (e, +/-Y_TWIN, upper_tube_start)
    neck_tilt = math.atan2(e, p.upper_tube_start)
    neck_len = math.hypot(e, p.upper_tube_start) + 0.044
    for sign in (-1.0, 1.0):
        _add_box(
            bm,
            (0.064, 0.056, neck_len),
            (0.5 * e, sign * Y_TWIN, 0.5 * p.upper_tube_start + 0.012),
            rot_mat=Matrix.Rotation(neck_tilt, 4, "Y"),
            bevel=0.0055,
            bevel_segments=2,
            mat_idx=1,
        )
    # Recessed cross-web linking the two gooseneck arms
    _add_box(
        bm,
        (0.042, 2.0 * Y_TWIN - 0.020, 0.088),
        (0.58 * e, 0.0, 0.56 * p.upper_tube_start + 0.016),
        rot_mat=Matrix.Rotation(neck_tilt, 4, "Y"),
        bevel=0.0040,
        bevel_segments=2,
        mat_idx=4,
    )

    # 2. Twin parallel dark-anodized Ti structural barrels at (e, +/-Y_TWIN)
    #    Keep outer surface strictly unobstructed past z = upper_tube_start + 0.044 so mid_sleeve
    #    glides cleanly up to s = 0.160 m at 0% stowed with +16 mm physical clearance!
    for sign in (-1.0, 1.0):
        m_tube = Matrix.Translation(Vector((e, sign * Y_TWIN, 0.0)))
        # Main precision-ground dark-Ti barrel
        _add_chamfered_cylinder(
            bm, R_UPPER_TUBE, p.upper_tube_start, p.upper_tube_end, chamfer=0.004, segments=36, mat_idx=0, matrix=m_tube
        )
        # Upper machined boss collar (strictly within [upper_tube_start, upper_tube_start + 0.044])
        _add_chamfered_cylinder(
            bm,
            R_UPPER_TUBE + 0.009,
            p.upper_tube_start,
            p.upper_tube_start + 0.044,
            chamfer=0.0040,
            segments=36,
            mat_idx=1,
            matrix=m_tube,
        )
        # Lower brushed-stainless internal guide bushing collar at bottom tip of each upper tube
        _add_chamfered_cylinder(
            bm,
            R_UPPER_TUBE + 0.0025,
            p.upper_tube_end - 0.055,
            p.upper_tube_end,
            chamfer=0.0030,
            segments=36,
            mat_idx=2,
            matrix=m_tube,
        )

    # 3. Upper twin-bore CNC clamp yoke plate tying both barrels together cleanly above stowed travel
    z_top_clamp = p.upper_tube_start + 0.022
    _add_box(
        bm,
        (0.088, 2.0 * Y_TWIN + 0.024, 0.044),
        (e, 0.0, z_top_clamp),
        bevel=0.0045,
        bevel_segments=2,
        mat_idx=1,
    )
    for sx in (-1.0, 1.0):
        for sy in (-0.036, +0.036):
            _add_socket_bolt(
                bm,
                (e + sx * 0.044, sy, z_top_clamp),
                (sx, 0.0, 0.0),
                bolt_r=0.0062,
                bolt_h=0.0036,
                mat_bolt=2,
                mat_recess=0,
            )

    return finalize_mesh(name, bm, m_list)


def _build_mid_sleeve_mesh(name: str, p: ALRParams, mats: dict[str, Any]) -> Any:
    """Twin parallel corrugated stainless bellows sleeves + massive double-bore Crosshead Collar C."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Ti_Dark"],       # 0 (twin sliding dark-Ti barrels & collar clevis cheeks)
        mats["Mat_Steel_Brushed"], # 1 (twin 16-rib corrugated stainless bellows & fasteners)
        mats["Mat_Kapton_Gold"],   # 2 (restrained narrow amber-gold Kapton thermal bands)
        mats["Mat_Alum_CNC"],      # 3 (massive double-bore Crosshead Collar C & upper clamp bridge)
        mats["Mat_MoS2_Pin"],      # 4 (outboard Heim clevis pins)
    ]

    # 1. Two parallel sliding barrels + Kapton bands + 16-rib corrugated stainless bellows at +/-Y_TWIN
    for sign in (-1.0, 1.0):
        m_tube = Matrix.Translation(Vector((0.0, sign * Y_TWIN, 0.0)))

        # Main dark-Ti sliding barrel [-mid_sleeve_up, +mid_sleeve_down]
        _add_chamfered_cylinder(
            bm, R_MID_BARREL, -p.mid_sleeve_up, +p.mid_sleeve_down, chamfer=0.004, segments=36, mat_idx=0, matrix=m_tube
        )
        # Upper machined CNC wiper gland collar + 6 radial socket screws
        _add_chamfered_cylinder(
            bm,
            R_MID_BARREL + 0.008,
            -p.mid_sleeve_up,
            -p.mid_sleeve_up + 0.062,
            chamfer=0.005,
            segments=36,
            mat_idx=3,
            matrix=m_tube,
        )
        _add_barrel_socket_screws(
            bm,
            R_MID_BARREL + 0.0075,
            -p.mid_sleeve_up + 0.031,
            count=6,
            bolt_r=0.0052,
            bolt_h=0.0032,
            matrix=m_tube,
            mat_bolt=1,
            mat_recess=0,
        )

        # Restrained narrow amber-gold Kapton thermal band (55 mm) framed by dark-Ti clamp rings
        _add_chamfered_cylinder(bm, R_MID_BARREL + 0.006, -0.492, -0.480, chamfer=0.0022, segments=36, mat_idx=0, matrix=m_tube)
        _add_chamfered_cylinder(bm, R_MID_BARREL + 0.004, -0.480, -0.425, chamfer=0.0022, segments=48, mat_idx=2, matrix=m_tube)
        _add_chamfered_cylinder(bm, R_MID_BARREL + 0.006, -0.425, -0.413, chamfer=0.0022, segments=36, mat_idx=0, matrix=m_tube)

        # Crisp 16-rib corrugated stainless-steel dust-bellows sleeve (z in [-0.402, -0.098])
        _add_chamfered_cylinder(bm, R_MID_BARREL + 0.006, -0.412, -0.400, chamfer=0.0022, segments=40, mat_idx=1, matrix=m_tube)
        n_ribs = 16
        z_b0, z_b1 = -0.400, -0.098
        samples_per_rib = 6
        bellows_prof: list[tuple[float, float]] = [(R_MID_BARREL, z_b0)]
        total_samples = n_ribs * samples_per_rib
        for i in range(total_samples + 1):
            u = i / float(total_samples)
            z = z_b0 + (z_b1 - z_b0) * u
            wave = 0.5 - 0.5 * math.cos(2.0 * math.pi * n_ribs * u)
            r = (R_MID_BARREL + 0.0005) + (R_BELLOWS_CREST - R_MID_BARREL - 0.0005) * (wave ** 0.82)
            bellows_prof.append((r, z))
        bellows_prof.append((R_MID_BARREL, z_b1))
        _add_revolved_profile(bm, bellows_prof, segments=48, closed_loop=False, mat_idx=1, matrix=m_tube)
        _add_chamfered_cylinder(bm, R_MID_BARREL + 0.006, -0.100, -0.088, chamfer=0.0022, segments=40, mat_idx=1, matrix=m_tube)

        # Cylindrical heavy boss on Crosshead Collar C wrapping each parallel tube
        _add_chamfered_cylinder(
            bm, R_COLLAR_BOSS, -0.078, +0.078, chamfer=0.0065, segments=36, mat_idx=3, matrix=m_tube
        )

        # Lower dark-Ti + stainless piston wiper gland below Crosshead Collar C
        _add_chamfered_cylinder(bm, R_MID_BARREL + 0.004, +0.078, +0.130, chamfer=0.004, segments=36, mat_idx=0, matrix=m_tube)
        _add_chamfered_cylinder(
            bm, R_MID_BARREL - 0.004, +0.128, +p.mid_sleeve_down + 0.018, chamfer=0.004, segments=32, mat_idx=1, matrix=m_tube
        )
        _add_chamfered_cylinder(
            bm, R_PISTON_ROD + 0.008, +p.mid_sleeve_down + 0.016, +p.mid_sleeve_down + 0.032, chamfer=0.003, segments=32, mat_idx=0, matrix=m_tube
        )

    # 2. Signature mid-span CNC twin-bore bridge clamp tying the tops of both mid sleeves rigidly
    #    Sits dead-center mid-leg when deployed (s = 0.90..0.98 m) and clears upper yoke by +16 mm when stowed!
    z_up_bridge = -p.mid_sleeve_up + 0.038
    _add_box(
        bm,
        (0.104, 2.0 * Y_TWIN + 0.034, 0.076),
        (0.0, 0.0, z_up_bridge),
        bevel=0.0050,
        bevel_segments=2,
        mat_idx=3,
    )
    # Recessed dark-Ti central shear pocket + 4 socket bolts front & back
    _add_box(
        bm,
        (0.108, 0.062, 0.048),
        (0.0, 0.0, z_up_bridge),
        bevel=0.0025,
        mat_idx=0,
    )
    for sx in (-1.0, 1.0):
        for sy in (-0.018, +0.018):
            for dz in (-0.014, +0.014):
                _add_socket_bolt(
                    bm,
                    (sx * 0.054, sy, z_up_bridge + dz),
                    (sx, 0.0, 0.0),
                    bolt_r=0.0054,
                    bolt_h=0.0032,
                    mat_bolt=1,
                    mat_recess=0,
                )

    # 3. Massive CNC-machined Double-Bore Crosshead Collar C centered at (0, 0, 0)
    # Spans cleanly across both parallel tubes (y in [-0.146, +0.146 m])
    _add_box(
        bm,
        (0.118, 2.0 * Y_TWIN + 0.120, 0.148),
        (0.0, 0.0, 0.0),
        bevel=0.0065,
        bevel_segments=2,
        mat_idx=3,
    )
    # Recessed dark-Ti central structural cross-web pocket + 4 socket bolts front & back
    _add_box(
        bm,
        (0.122, 0.068, 0.094),
        (0.0, 0.0, 0.0),
        bevel=0.0030,
        mat_idx=0,
    )
    for sx in (-1.0, 1.0):
        for sy in (-0.020, +0.020):
            for dz in (-0.028, +0.028):
                _add_socket_bolt(
                    bm,
                    (sx * 0.061, sy, dz),
                    (sx, 0.0, 0.0),
                    bolt_r=0.0060,
                    bolt_h=0.0036,
                    mat_bolt=1,
                    mat_recess=0,
                )

    # 4. Heavy outboard Heim clevis ears at (x = +collar_ear_n, y = +/-collar_ear_y, z = 0)
    # collar_ear_y = 0.192 m gives +50 mm clearance from the outer bellows crest (0.142 m)!
    for sign in (-1.0, 1.0):
        # Thick CNC shoulder outrigger bridging from Crosshead Collar C (0.140) -> Heim clevis (0.192)
        _add_box(
            bm,
            (0.068, 0.056, 0.088),
            (0.5 * p.collar_ear_n + 0.008, sign * (p.collar_ear_y - 0.032), 0.0),
            bevel=0.0050,
            bevel_segments=2,
            mat_idx=3,
        )
        # Twin upper/lower forged dark-Ti Heim clevis ears
        for dz in (-0.026, +0.026):
            _add_box(
                bm,
                (0.058, 0.054, 0.017),
                (p.collar_ear_n, sign * p.collar_ear_y, dz),
                bevel=0.0035,
                bevel_segments=2,
                mat_idx=0,
            )
        # Oversized MoS2 vertical Heim pivot pin + top/bottom retainer caps
        m_pin = Matrix.Translation(Vector((p.collar_ear_n, sign * p.collar_ear_y, 0.0)))
        _add_chamfered_cylinder(bm, 0.0135, -0.042, +0.042, chamfer=0.0022, segments=22, matrix=m_pin, mat_idx=4)
        for sz in (-1.0, 1.0):
            z0, z1 = sz * 0.035, sz * 0.040
            _add_chamfered_cylinder(
                bm, 0.0185, min(z0, z1), max(z0, z1), chamfer=0.0015, segments=22, matrix=m_pin, mat_idx=0
            )

    return finalize_mesh(name, bm, m_list)


def _build_inner_piston_mesh(name: str, p: ALRParams, mats: dict[str, Any]) -> Any:
    """Two parallel mirror-chrome hydraulic piston rods + forged twin-rod ankle yoke -> single central ball-joint."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Chrome_Piston"], # 0 (twin mirror-chrome piston rods)
        mats["Mat_Alum_CNC"],      # 1 (forged twin-rod spreader yoke & central ankle fork)
        mats["Mat_Ti_Mid"],        # 2 (captive spherical titanium ankle ball-joint)
        mats["Mat_MoS2_Pin"],      # 3 (transverse MoS2 ankle pin)
        mats["Mat_Ti_Dark"],       # 4 (lower stop collars, pin washers, bridge recess)
        mats["Mat_Steel_Brushed"], # 5 (recessed socket screws)
    ]

    # 1. Two parallel mirror-chrome hydraulic piston rods at (0, +/-Y_TWIN), z in [-inner_rod_length, -0.150]
    for sign in (-1.0, 1.0):
        m_rod = Matrix.Translation(Vector((0.0, sign * Y_TWIN, 0.0)))
        _add_chamfered_cylinder(
            bm, R_PISTON_ROD, -p.inner_rod_length, -0.150, chamfer=0.003, segments=36, mat_idx=0, matrix=m_rod
        )
        # Machined dark-Ti lower stop collar + 4 radial socket screws on each rod
        _add_chamfered_cylinder(bm, R_PISTON_ROD + 0.010, -0.206, -0.155, chamfer=0.0045, segments=32, mat_idx=4, matrix=m_rod)
        _add_barrel_socket_screws(
            bm,
            R_PISTON_ROD + 0.0095,
            -0.180,
            count=4,
            phase_rad=math.radians(45.0),
            bolt_r=0.0048,
            bolt_h=0.0030,
            matrix=m_rod,
            mat_bolt=5,
            mat_recess=4,
        )
        # Circular CNC rod-socket boss seated into the twin-rod spreader bridge
        _add_chamfered_cylinder(bm, R_PISTON_ROD + 0.011, -0.165, -0.116, chamfer=0.0045, segments=32, mat_idx=1, matrix=m_rod)

    # 2. Forged twin-rod ankle spreader bridge (z in [-0.165, -0.115], well clear of #6 pillow blocks even at 60 deg Wide!)
    _add_box(
        bm,
        (0.068, 2.0 * Y_TWIN + 0.072, 0.050),
        (0.0, 0.0, -0.140),
        bevel=0.0055,
        bevel_segments=2,
        mat_idx=1,
    )
    # Recessed dark-Ti central shear pocket + 4 socket bolts on front & back of spreader bridge
    _add_box(
        bm,
        (0.072, 0.070, 0.032),
        (0.0, 0.0, -0.140),
        bevel=0.0025,
        mat_idx=4,
    )
    for sx in (-1.0, 1.0):
        for sy in (-0.022, +0.022):
            _add_socket_bolt(
                bm,
                (sx * 0.036, sy, -0.140),
                (sx, 0.0, 0.0),
                bolt_r=0.0050,
                bolt_h=0.0032,
                mat_bolt=5,
                mat_recess=4,
            )

    # 3. Converging forged CNC ankle fork cheeks (fit cleanly INSIDE scaled #6 pillow-block inner gap +/-0.0747 m!)
    #    Cheek center at y = +/-0.059 m, thickness 0.020 m -> outer face +/-0.069 m (+5.7 mm clearance per side!)
    for sign in (-1.0, 1.0):
        # Diagonal forged load-path strut converging from rod boss (+/-0.082, z=-0.120) -> fork cheek (+/-0.059, z=-0.058)
        _add_strut_between(
            bm,
            (0.0, sign * Y_TWIN, -0.128),
            (0.0, sign * 0.059, -0.055),
            width_t=0.024,
            depth_r=0.064,
            up_hint=Vector((1.0, 0.0, 0.0)),
            bevel=0.0040,
            mat_idx=1,
        )
        # Main vertical ankle fork cheek embracing the central ball-joint at (0, 0, 0)
        _add_box(
            bm,
            (0.068, 0.020, 0.092),
            (0.0, sign * 0.059, -0.024),
            bevel=0.0045,
            bevel_segments=2,
            mat_idx=1,
        )

    # Central horizontal fork crown linking the twin cheeks above the ball-joint
    _add_box(
        bm,
        (0.064, 0.118, 0.038),
        (0.0, 0.0, -0.092),
        bevel=0.0045,
        bevel_segments=2,
        mat_idx=1,
    )

    # 4. Transverse MoS2-lubricated titanium ankle pin spanning cleanly into #6 pillow-block bearings
    pin_rot = Matrix.Rotation(math.radians(90.0), 4, "X")
    _add_chamfered_cylinder(bm, 0.016, -0.084, +0.084, chamfer=0.0025, segments=24, matrix=pin_rot, mat_idx=3)
    for sign in (-1.0, 1.0):
        z0, z1 = sign * 0.069, sign * 0.074
        _add_chamfered_cylinder(
            bm, 0.023, min(z0, z1), max(z0, z1), chamfer=0.0018, segments=24, matrix=pin_rot, mat_idx=4
        )

    # 5. Captive spherical titanium ankle ball-joint centered at exact Tip (0, 0, 0)
    _add_sphere(bm, 0.048, (0.0, 0.0, 0.0), u_segments=32, v_segments=20, mat_idx=2)

    return finalize_mesh(name, bm, m_list)


def _build_brace_outer_mesh(name: str, p: ALRParams, mats: dict[str, Any]) -> Any:
    """Reinforced heavy A-frame outer dark-Ti strut with ribbed stiffening collars & oversized Heim end."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Ti_Dark"],       # 0 (beefy dark-Ti outer telescoping barrel)
        mats["Mat_Steel_Brushed"], # 1 (threaded shank, stainless wiper & fasteners)
        mats["Mat_Ti_HeatTint"],   # 2 (oversized lower Heim rod-end near engine plume)
        mats["Mat_Alum_CNC"],      # 3 (heavy hex jam nut, ribbed stiffening collars & mouth gland)
    ]

    c_end = p.brace_clevis_end  # 0.075 m
    l_out = p.brace_outer_len   # 1.06 m

    # Oversized forged spherical titanium Heim rod-end eye at origin (0, 0, 0)
    _add_sphere(bm, 0.025, (0.0, 0.0, 0.0), u_segments=24, v_segments=16, mat_idx=2)
    _add_chamfered_cylinder(bm, 0.0185, 0.018, c_end + 0.012, chamfer=0.0025, segments=22, mat_idx=1)
    # Heavy hex jam nut + shoulder transition
    _add_chamfered_cylinder(bm, 0.0335, c_end - 0.002, c_end + 0.030, chamfer=0.0032, segments=6, mat_idx=3)
    # Beefy dark-anodized titanium outer telescoping barrel
    _add_chamfered_cylinder(
        bm, R_BRACE_OUTER, c_end + 0.026, c_end + l_out, chamfer=0.0038, segments=32, mat_idx=0
    )
    # Twin machined CNC ribbed stiffening collar bands along outer barrel
    for z_ring in (c_end + 0.120, c_end + 0.520):
        _add_chamfered_cylinder(bm, R_BRACE_OUTER + 0.0045, z_ring, z_ring + 0.044, chamfer=0.0032, segments=32, mat_idx=3)
        _add_chamfered_cylinder(bm, R_BRACE_OUTER + 0.0022, z_ring + 0.016, z_ring + 0.028, chamfer=0.0018, segments=32, mat_idx=0)
    # Heavy CNC + brushed-stainless mouth wiper gland collar + 4 radial socket screws
    _add_chamfered_cylinder(
        bm, R_BRACE_OUTER + 0.006, c_end + l_out - 0.046, c_end + l_out + 0.008, chamfer=0.0038, segments=32, mat_idx=3
    )
    _add_barrel_socket_screws(
        bm,
        R_BRACE_OUTER + 0.0055,
        c_end + l_out - 0.020,
        count=4,
        bolt_r=0.0044,
        bolt_h=0.0028,
        mat_bolt=1,
        mat_recess=0,
    )
    _add_chamfered_cylinder(
        bm, R_BRACE_INNER + 0.0065, c_end + l_out + 0.006, c_end + l_out + 0.020, chamfer=0.0025, segments=28, mat_idx=1
    )

    return finalize_mesh(name, bm, m_list)


def _build_brace_inner_mesh(name: str, p: ALRParams, mats: dict[str, Any]) -> Any:
    """Reinforced heavy A-frame inner mirror-chrome rod + oversized spherical Heim rod-end."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Chrome_Piston"], # 0 (mirror-chrome inner rod)
        mats["Mat_Steel_Brushed"], # 1 (oversized Heim rod-end eye)
        mats["Mat_Alum_CNC"],      # 2 (heavy hex jam nut & shoulder)
    ]

    c_end = p.brace_clevis_end
    l_in = p.brace_inner_len

    _add_sphere(bm, 0.0235, (0.0, 0.0, 0.0), u_segments=24, v_segments=16, mat_idx=1)
    _add_chamfered_cylinder(bm, 0.0225, 0.018, c_end + 0.006, chamfer=0.0025, segments=22, mat_idx=2)
    _add_chamfered_cylinder(bm, 0.0265, c_end - 0.002, c_end + 0.024, chamfer=0.0028, segments=6, mat_idx=2)
    _add_chamfered_cylinder(bm, R_BRACE_INNER, c_end + 0.020, c_end + l_in, chamfer=0.0025, segments=28, mat_idx=0)

    return finalize_mesh(name, bm, m_list)


def _build_leg_parts(
    p: ALRParams,
    leg_idx: int,
    state: LegKinematics,
    mats: dict[str, Any],
) -> dict[str, Any]:
    """Build all canonical local-space animated parts for leg ``leg_idx``."""
    del state  # local-space meshes are posed cleanly by pose_tier_rig()
    pfx = f"ALR37_Leg{leg_idx}"
    return {
        "upper_tube": _build_upper_tube_mesh(f"{pfx}_UpperTube", p, mats),
        "mid_sleeve": _build_mid_sleeve_mesh(f"{pfx}_MidSleeve", p, mats),
        "inner_piston": _build_inner_piston_mesh(f"{pfx}_InnerPiston", p, mats),
        "brace1_outer": _build_brace_outer_mesh(f"{pfx}_Brace1Outer", p, mats),
        "brace1_inner": _build_brace_inner_mesh(f"{pfx}_Brace1Inner", p, mats),
        "brace2_outer": _build_brace_outer_mesh(f"{pfx}_Brace2Outer", p, mats),
        "brace2_inner": _build_brace_inner_mesh(f"{pfx}_Brace2Inner", p, mats),
    }


def build_hooks() -> TierGeometryHooks:
    """Return canonical :class:`TierGeometryHooks` for ``ALR-37 'Intrepid'``."""
    return TierGeometryHooks(
        build_slim_flange=_build_slim_flange,
        build_compact_pads=_build_compact_pads,
        build_upper_wrap_lugs=_build_upper_wrap_lugs,
        build_leg_parts=_build_leg_parts,
        leg_parts_in_local_space=True,
    )


# ---------------------------------------------------------------------------
# CLI Entrypoint (--test offline verifier | default headless Blender render)
# ---------------------------------------------------------------------------


def _parse_args(argv: list[str]) -> argparse.Namespace:
    # Strip Blender's leading args when launched via `blender --python ...`
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    elif HAS_BLENDER:
        argv = []
    parser = argparse.ArgumentParser(description="ALR-37 'Intrepid' verifier & Cycles macro renderer")
    parser.add_argument("--test", action="store_true", help="Run pure-Python kinematics & clearance checks only")
    parser.add_argument("--samples", type=int, default=64, help="Cycles samples per panel (default: 64)")
    parser.add_argument("--threads", type=int, default=4, help="Cycles CPU threads (default: 4)")
    parser.add_argument(
        "--panel3",
        choices=("stowed", "compact"),
        default="stowed",
        help="Panel 3 mode (default: stowed)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)

    # Always run pure-Python kinematics & twin-tube clearance checks first
    report = verify()
    s = report["summary"]
    t = report["alr37_twin_clearances"]
    print(
        f"[ALR-37 'Intrepid'] VERIFIED (3/4/6 legs x 101 frames + 0.70x..1.35x stroke)\n"
        f"  Span (Steep / Nom / Wide):  {s['steep_span_m']:.2f} m / {s['nominal_span_m']:.2f} m / {s['wide_span_m']:.2f} m\n"
        f"  Belly (Steep / Nom / Wide): {s['steep_belly_clearance_m']:.2f} m / {s['nominal_belly_clearance_m']:.2f} m / {s['wide_belly_clearance_m']:.2f} m\n"
        f"  Stowed OD / Top Z:          {s['stowed_outer_diameter_m']:.2f} m / {s['stowed_top_z_m']:.2f} m (tank H={ALR37_PARAMS.ref_tank_h:.2f} m)\n"
        f"  Min Wall / Clevis / Nozzle: +{s['min_wall_clearance_m']*1000:.1f} mm / +{s['min_adjacent_clevis_gap_m']*1000:.1f} mm / +{s['wide_nozzle_clearance_m']*1000:.1f} mm\n"
        f"  Min Rod / 1.35x Engage:     +{s['min_overall_rod_engagement_m']*1000:.1f} mm / +{s['min_ext_135_rod_overlap_m']*1000:.1f} mm\n"
        f"  Twin Gap (Barrel/Bellows):  +{t['twin_barrel_gap_m']*1000:.1f} mm / +{t['twin_bellows_gap_m']*1000:.1f} mm\n"
        f"  Brace Clear (Bellows/Ring): +{t['min_brace_to_bellows_clear_m']*1000:.1f} mm / +{t['min_brace_to_flange_clear_m']*1000:.1f} mm"
    )

    if args.test:
        out_dir = _WORKSPACE_ROOT / "mods/OOPS_Parts/blender/out/tier_alr37"
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "verify_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        return 0

    if not HAS_BLENDER:
        print("ERROR: Blender bpy not available; run with --test or invoke via Blender 4.2 LTS.", file=sys.stderr)
        return 1

    render_tier_macro_suite(
        ALR37_SPEC,
        build_hooks(),
        out_dir=_WORKSPACE_ROOT / "mods/OOPS_Parts/blender/out/tier_alr37",
        final_sheet_path=_WORKSPACE_ROOT / "mods/OOPS_Parts/renders/blender_p4_alr37_macro.png",
        samples=args.samples,
        threads=args.threads,
        panel3_mode=args.panel3,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
