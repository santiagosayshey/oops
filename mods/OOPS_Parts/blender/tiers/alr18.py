"""ALR-18 'Phoenix' (1.875 m) — Tier Engineering Spec, Distinct Geometry & Macro Renderer.

Middle-child workhorse of the OOPS ALR articulated landing ring family (``size1p5``, ``advLanding``).
Distinct structural identity matching ``mods/OOPS_Parts/renders/spec_03_seven_size_family.jpg`` (1.875 m):
  - Heavy-walled bolted collar flange with stepped double-chamfer rim lips, perimeter bolted
    clevis boss plates, recessed underside weight-relief bays, and solid forged lower clevises.
  - Compact Rimless flush CNC tank brackets (R = 0.9375 m, 0.0 mm gap) with bolted shoulder ears.
  - Bolted heavy collar upper wrap-lugs with twin vertical stiffening ribs flanking the hinge
    bore and a stout brushless rotary actuator drum.
  - Mid-weight hard-anodized titanium barrel introducing OOPS's first corrugated bellows:
    a compact, punchy 11-rib stainless accordion sleeve capped by a thin gold Kapton thermal
    ring and machined aluminum clamping flanges, transitioning into a clean forged Collar C
    (zero inter-leg cross-tie bars).
  - Bright mirror-chrome inner piston into a machined stainless ankle yoke, stabilized by paired
    telescoping A-frame side braces with stepped machined mid-sleeves, locknuts, and titanium
    Heim rod-ends.

Usage:
  Offline kinematics & clearance check (sandboxed, zero bpy):
      .venv/bin/python mods/OOPS_Parts/blender/tiers/alr18.py --test

  Headless Cycles PBR 2x2 macro render (Blender 4.2.9 LTS):
      /home/schau/.local/bin/blender --background --python-exit-code 1 \\
          --python mods/OOPS_Parts/blender/tiers/alr18.py
"""

from __future__ import annotations

import math
from pathlib import Path
import sys
from typing import Any

# Ensure workspace root is importable when invoked directly as a script
_REPO_ROOT = Path(__file__).resolve().parents[4]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from mods.OOPS_Parts.blender.kinematics import ALRParams, LegKinematics
from mods.OOPS_Parts.blender.tiers.common import (
    HAS_BLENDER,
    TierGeometryHooks,
    TierSpec,
    finalize_mesh,
    verify_tier_kinematics,
)

if HAS_BLENDER:
    import bmesh  # type: ignore[import-not-found]
    from mathutils import Matrix, Vector  # type: ignore[import-not-found]

    from mods.OOPS_Parts.blender.alr_builder import (
        _add_barrel_socket_screws,
        _add_box,
        _add_chamfered_cylinder,
        _add_clevis_lug_at,
        _add_curved_plate,
        _add_extruded_xz_polygon,
        _add_radial_socket_bolt,
        _add_revolved_profile,
        _add_socket_bolt,
        _add_sphere,
    )


# ---------------------------------------------------------------------------
# Locked Kinematic & Engineering Specification (Pure Python)
# ---------------------------------------------------------------------------


ALR18_PARAMS = ALRParams(
    name="ALR-18 'Phoenix'",
    part_id="oops-alr-1875",
    diameter=1.875,
    flange_h=0.095,
    flange_z_min=-0.018,
    flange_z_max=0.077,
    z_brace=0.042,
    wrap_lug_h=0.270,
    anchor_a_radial_offset=0.036,
    anchor_b_radial_offset=0.028,
    brace_az_deg=24.0,
    num_legs=4,
    leg_azimuths_deg=(45.0, 135.0, 225.0, 315.0),
    # 2-stage telescoping main leg (stroke = 1.50 - 0.92 = 0.58 m)
    clevis_axis_offset=0.036,
    l_main_min=0.920,
    l_main_ext=1.500,
    upper_tube_start=0.048,
    upper_tube_end=0.650,
    collar_s_min=0.510,
    collar_s_ext=0.945,
    mid_sleeve_up=0.435,
    mid_sleeve_down=0.105,
    collar_ear_y=0.064,
    collar_ear_n=0.012,
    inner_rod_length=0.820,
    max_stroke_m=0.580,
    # Paired A-frame telescoping side braces
    brace_clevis_end=0.044,
    brace_outer_len=0.595,
    brace_inner_len=0.595,
    # Scaled Ribbed Saucer footpad
    footpad_ankle_h=0.058,
    footpad_radius=0.185,
    # Stances
    steep_splay_deg=30.0,
    nominal_splay_deg=45.0,
    wide_splay_deg=60.0,
    # Reference 1.875 m propellant tank & Cheetah/Poodle-1.875 vacuum bell
    ref_tank_h=1.60,
    ref_nozzle_z=-0.52,
)

ALR18_SPEC = TierSpec(
    key="alr18",
    part_id="oops-alr-1875",
    vab_title="ALR-18 'Phoenix' Articulated Landing Ring",
    short_name="ALR-18 'Phoenix'",
    subtitle="BOLTED COLLAR | 11-RIB STAINLESS BELLOWS | A-FRAME BRACES",
    params=ALR18_PARAMS,
    detail_scale=0.80,
    default_footpad="Footpad_1_Saucer",
    mass=0.34,
    cost=2150,
    entry_cost=8200,
    crash_tolerance=14.0,
    tech_required="advLanding",
    bulkhead_profile="size1p5",
    description=(
        "For years, 1.875 m landers suffered the classic middle-child syndrome: too chunky for "
        "toothpick struts, too skinny for heavy orbital hardware, and routinely parked on four "
        "duct-taped compromises. The ALR-18 'Phoenix' finally gives the 1.875 m class its own "
        "bespoke bolted-collar landing ring, complete with paired telescoping A-frames and the "
        "debut of OOPS's compact corrugated stainless dust bellows—engineered to keep Duna fines "
        "out of the chrome pistons and Jebediah's tea upright on 15-degree crater rims."
    ),
)


# ---------------------------------------------------------------------------
# Distinct 1.875 m Geometry Builders (Blender 4.2 LTS)
# ---------------------------------------------------------------------------


def _build_slim_flange(p: ALRParams, mats: dict[str, Any]) -> list[Any]:
    """Heavy-walled bolted collar flange with stepped lips, bolted boss plates & relief bays."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Alum_CNC"],       # 0 (bolted collar ring & underside ribs)
        mats["Mat_Steel_Brushed"],  # 1 (recessed SHCS fasteners & clamping bolts)
        mats["Mat_Ti_HeatTint"],    # 2 (forged lower nozzle-facing clevises)
        mats["Mat_MoS2_Pin"],       # 3 (clevis hinge pins)
        mats["Mat_Ti_Dark"],        # 4 (bolt counterbores, collar waist band, retainers)
        mats["Mat_Ti_Mid"],         # 5 (perimeter bolted clevis boss plates)
    ]

    r_tank = p.radius
    r_out = p.r_b  # 0.9655 m
    r_waist = r_out - 0.0055
    r_in = r_tank - 0.105
    z_lo = p.flange_z_min  # -0.018 m
    z_hi = p.flange_z_max  # +0.077 m
    z_mid = p.flange_z_center  # +0.0295 m

    # Heavy-walled stepped bolted collar cross-section:
    # proud upper & lower chamfered lip flanges framing a recessed waist channel,
    # with deep machined underside weight-relief bay.
    collar_profile = [
        (r_in, z_hi),
        (r_out - 0.007, z_hi),
        (r_out, z_hi - 0.007),
        (r_out, z_hi - 0.020),
        (r_waist, z_hi - 0.024),
        (r_waist, z_lo + 0.024),
        (r_out, z_lo + 0.020),
        (r_out, z_lo + 0.007),
        (r_out - 0.007, z_lo),
        (r_out - 0.030, z_lo),
        (r_out - 0.030, z_lo + 0.036),
        (r_in + 0.028, z_lo + 0.036),
        (r_in + 0.028, z_lo),
        (r_in, z_lo),
    ]
    _add_revolved_profile(bm, collar_profile, segments=72, closed_loop=True, mat_idx=0)

    # Recessed dark-anodized collar waist accent ring (gives crisp two-tone bolted-collar depth)
    _add_revolved_profile(
        bm,
        [
            (r_waist - 0.001, z_hi - 0.025),
            (r_waist + 0.0018, z_hi - 0.027),
            (r_waist + 0.0018, z_lo + 0.027),
            (r_waist - 0.001, z_lo + 0.025),
        ],
        segments=72,
        closed_loop=True,
        mat_idx=4,
    )

    # 18 machined radial stiffening webs dividing underside bay into clean weight-relief pockets
    num_webs = 18
    r_web_mid = 0.5 * ((r_out - 0.029) + (r_in + 0.027))
    web_rad_len = (r_out - 0.029) - (r_in + 0.027) + 0.006
    for i in range(num_webs):
        ang = (2.0 * math.pi * i) / num_webs
        ca, sa = math.cos(ang), math.sin(ang)
        rot_z = Matrix.Rotation(ang, 4, "Z")
        _add_box(
            bm,
            (web_rad_len, 0.018, 0.034),
            (r_web_mid * ca, r_web_mid * sa, z_lo + 0.018),
            rot_mat=rot_z,
            bevel=0.0022,
            mat_idx=0,
        )

    # 24 top-flange countersunk socket-head bolts
    for i in range(24):
        ang = (2.0 * math.pi * i) / 24.0 + math.radians(7.5)
        ca, sa = math.cos(ang), math.sin(ang)
        _add_socket_bolt(
            bm,
            ((r_out - 0.017) * ca, (r_out - 0.017) * sa, z_hi),
            (0.0, 0.0, 1.0),
            bolt_r=0.0068,
            bolt_h=0.0040,
            mat_bolt=1,
            mat_recess=4,
        )

    # Prominent perimeter bolted boss plates under each leg station (bridges collar to upper wrap-lug)
    for az_deg in p.leg_azimuths_deg:
        u_az = math.radians(az_deg)
        _add_curved_plate(
            bm,
            r_waist - 0.006,
            r_out + 0.0065,
            z_lo + 0.008,
            z_hi - 0.006,
            u_az,
            math.radians(5.4),
            arc_segments=10,
            bevel_edge=0.0020,
            mat_idx=5,
        )
        for d_az in (-3.8, +3.8):
            for bz in (z_lo + 0.022, z_hi - 0.020):
                _add_radial_socket_bolt(
                    bm,
                    r_out + 0.0060,
                    u_az + math.radians(d_az),
                    bz,
                    bolt_r=0.0064,
                    bolt_h=0.0038,
                    mat_bolt=1,
                    mat_recess=4,
                )

    # Prominent bolted clevis boss plates + solid forged lower clevises at exact B1/B2
    for az_deg in p.leg_azimuths_deg:
        for sign in (-1.0, 1.0):
            b_az = math.radians(az_deg + sign * p.brace_az_deg)
            ca, sa = math.cos(b_az), math.sin(b_az)
            r_dir = Vector((ca, sa, 0.0))

            # Raised bolted clevis boss plate hugging the collar waist
            _add_curved_plate(
                bm,
                r_waist - 0.006,
                r_out + 0.007,
                z_lo + 0.006,
                z_hi - 0.005,
                b_az,
                math.radians(4.3),
                arc_segments=10,
                bevel_edge=0.0020,
                mat_idx=5,
            )
            # 4 perimeter socket-head bolts locking the clevis boss plate to the collar
            for d_az in (-3.0, +3.0):
                for bz in (z_lo + 0.022, z_hi - 0.019):
                    _add_radial_socket_bolt(
                        bm,
                        r_out + 0.0065,
                        b_az + math.radians(d_az),
                        bz,
                        bolt_r=0.0060,
                        bolt_h=0.0036,
                        mat_bolt=1,
                        mat_recess=4,
                    )

            # Solid forged lower clevis lugs centered at exact B1/B2 (Z = z_brace = +0.042 m)
            b_pt = Vector((p.r_b * ca, p.r_b * sa, p.z_brace))
            _add_clevis_lug_at(
                bm,
                b_pt,
                r_dir,
                cheek_gap=0.028,
                cheek_thick=0.012,
                cheek_depth=0.052,
                cheek_height=0.052,
                pin_radius=0.0090,
                mat_body=2,
                mat_pin=3,
                mat_collar=4,
            )

    # Clean intermediate radial perimeter bolts at mid-bay between adjacent legs
    for i, az_deg in enumerate(p.leg_azimuths_deg):
        next_az = p.leg_azimuths_deg[(i + 1) % len(p.leg_azimuths_deg)]
        span = (next_az - az_deg) % 360.0
        mid_az = math.radians(az_deg + 0.5 * span)
        _add_radial_socket_bolt(
            bm,
            r_waist + 0.0014,
            mid_az,
            z_mid,
            bolt_r=0.0064,
            bolt_h=0.0038,
            mat_bolt=1,
            mat_recess=4,
        )

    return [finalize_mesh("ALR18_SlimFlange", bm, m_list)]


def _build_compact_pads(p: ALRParams, mats: dict[str, Any]) -> list[Any]:
    """Compact Rimless flush curved CNC tank brackets (R = 0.9375 m, 0.0 mm gap) w/ bolted ears."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Alum_CNC"],       # 0 (flush curved CNC tank brackets)
        mats["Mat_Steel_Brushed"],  # 1 (socket-head bolts)
        mats["Mat_Ti_HeatTint"],    # 2 (gusset spine & nozzle-facing lower clevises)
        mats["Mat_MoS2_Pin"],       # 3 (hinge pins)
        mats["Mat_Ti_Dark"],        # 4 (counterbore recesses & retainers)
        mats["Mat_Ti_Mid"],         # 5 (stepped central clevis boss)
    ]

    for az_deg in p.leg_azimuths_deg:
        # 2 flush curved tank brackets with bolted shoulder ears per leg at B1 / B2
        for sign in (-1.0, 1.0):
            b_az = math.radians(az_deg + sign * p.brace_az_deg)
            ca, sa = math.cos(b_az), math.sin(b_az)
            r_dir = Vector((ca, sa, 0.0))
            rot_z = Matrix.Rotation(b_az, 4, "Z")

            # Wide flush curved shoulder-ear bracket biting 36 mm inside tank wall (zero gap, Z > 0)
            _add_curved_plate(
                bm,
                p.radius - 0.036,
                p.radius + 0.010,
                0.010,
                0.104,
                b_az,
                math.radians(4.6),
                arc_segments=12,
                bevel_edge=0.0018,
                mat_idx=0,
            )
            # Stepped raised machined central clevis boss plate
            _add_curved_plate(
                bm,
                p.radius + 0.008,
                p.radius + 0.014,
                0.016,
                0.096,
                b_az,
                math.radians(2.4),
                arc_segments=10,
                bevel_edge=0.0016,
                mat_idx=5,
            )
            # 4 recessed socket bolts anchored through the bolted shoulder ears
            for d_az in (-3.35, +3.35):
                for bz in (0.030, 0.084):
                    _add_radial_socket_bolt(
                        bm,
                        p.radius + 0.0095,
                        b_az + math.radians(d_az),
                        bz,
                        bolt_r=0.0062,
                        bolt_h=0.0036,
                        mat_bolt=1,
                        mat_recess=4,
                    )

            # Backing gusset strictly inside pad Z bounds
            spine_xz = [
                (p.radius - 0.016, 0.016),
                (p.radius + 0.014, 0.016),
                (p.radius + 0.014, 0.090),
                (p.radius - 0.016, 0.096),
            ]
            _add_extruded_xz_polygon(
                bm,
                spine_xz,
                -0.022,
                +0.022,
                matrix=rot_z,
                bevel=0.0025,
                bevel_segments=2,
                mat_idx=2,
            )

            # Forged lower clevis centered at B1 / B2 (Z = z_brace = +0.042 m)
            b_pt = Vector((p.r_b * ca, p.r_b * sa, p.z_brace))
            _add_clevis_lug_at(
                bm,
                b_pt,
                r_dir,
                cheek_gap=0.028,
                cheek_thick=0.012,
                cheek_depth=0.048,
                cheek_height=0.050,
                pin_radius=0.0090,
                mat_body=2,
                mat_pin=3,
                mat_collar=4,
            )

        # Flush curved lower continuation bracket directly under each upper wrap-lug
        u_az = math.radians(az_deg)
        _add_curved_plate(
            bm,
            p.radius - 0.036,
            p.radius + 0.018,
            0.010,
            0.130,
            u_az,
            math.radians(5.4),
            arc_segments=12,
            bevel_edge=0.0018,
            mat_idx=0,
        )
        for d_az in (-3.6, +3.6):
            _add_radial_socket_bolt(
                bm,
                p.radius + 0.0175,
                u_az + math.radians(d_az),
                0.042,
                bolt_r=0.0066,
                bolt_h=0.0038,
                mat_bolt=1,
                mat_recess=4,
            )

    return [finalize_mesh("ALR18_CompactRimless", bm, m_list)]


def _build_upper_wrap_lugs(p: ALRParams, mats: dict[str, Any]) -> list[Any]:
    """Bolted heavy collar wrap-lugs with twin vertical stiffening ribs & rotary actuator drum."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Alum_CNC"],       # 0 (bolted collar wrap saddle & stiffening ribs)
        mats["Mat_Steel_Brushed"],  # 1 (fasteners)
        mats["Mat_Ti_Dark"],        # 2 (forged hinge cheeks, actuator housing, recesses)
        mats["Mat_MoS2_Pin"],       # 3 (hinge pins)
        mats["Mat_Ti_Mid"],         # 4 (machined saddle bolster)
    ]

    for az_deg in p.leg_azimuths_deg:
        az = math.radians(az_deg)
        ca, sa = math.cos(az), math.sin(az)
        r_dir = Vector((ca, sa, 0.0))
        tan_dir = Vector((-sa, ca, 0.0))
        up = Vector((0.0, 0.0, 1.0))
        rot_z = Matrix.Rotation(az, 4, "Z")

        # Flush bolted collar wrap-saddle hugging R = 0.9375 m (0.0 mm gap)
        _add_curved_plate(
            bm,
            p.radius - 0.010,
            p.radius + 0.020,
            0.068,
            p.wrap_lug_h + 0.095,
            az,
            math.radians(5.8),
            arc_segments=12,
            bevel_edge=0.0022,
            mat_idx=0,
        )
        # Raised machined bolster frame between the bolted ear strips
        _add_curved_plate(
            bm,
            p.radius + 0.018,
            p.radius + 0.024,
            0.088,
            p.wrap_lug_h + 0.078,
            az,
            math.radians(3.4),
            arc_segments=10,
            bevel_edge=0.0018,
            mat_idx=4,
        )

        # 6 recessed socket-head collar bolts along the saddle flanks
        for d_az in (-4.2, +4.2):
            for bz in (0.115, 0.225, 0.330):
                _add_radial_socket_bolt(
                    bm,
                    p.radius + 0.0195,
                    az + math.radians(d_az),
                    bz,
                    bolt_r=0.0068,
                    bolt_h=0.0038,
                    mat_bolt=1,
                    mat_recess=2,
                )

        # Twin vertical stiffening ribs flanking the upper hinge bore (ALR-18 signature!)
        rib_xz = [
            (p.radius + 0.014, 0.086),
            (p.radius + 0.032, 0.096),
            (p.r_a + 0.010, p.wrap_lug_h - 0.046),
            (p.r_a + 0.010, p.wrap_lug_h + 0.044),
            (p.radius + 0.032, p.wrap_lug_h + 0.072),
            (p.radius + 0.014, p.wrap_lug_h + 0.084),
        ]
        for sign in (-1.0, 1.0):
            y_in = sign * 0.032
            y_out = sign * 0.049
            _add_extruded_xz_polygon(
                bm,
                rib_xz,
                min(y_in, y_out),
                max(y_in, y_out),
                matrix=rot_z,
                bevel=0.0022,
                bevel_segments=2,
                mat_idx=0,
            )

        # Forged twin hinge cheeks projecting out to Anchor A (r_a = 0.9735, z = 0.270)
        a_pt = Vector((p.r_a * ca, p.r_a * sa, p.wrap_lug_h))
        _add_clevis_lug_at(
            bm,
            a_pt,
            r_dir,
            cheek_gap=0.058,
            cheek_thick=0.018,
            cheek_depth=0.080,
            cheek_height=0.088,
            pin_radius=0.0145,
            mat_body=2,
            mat_pin=3,
            mat_collar=0,
        )

        # Stout brushless rotary deployment actuator drum (+tan cheek)
        act_rot = Matrix((up, r_dir, tan_dir)).transposed().to_4x4()
        drum_pos = a_pt + tan_dir * 0.055
        xf_drum = Matrix.Translation(drum_pos) @ act_rot
        _add_chamfered_cylinder(bm, 0.037, 0.0, 0.044, chamfer=0.0035, segments=28, matrix=xf_drum, mat_idx=2)
        _add_chamfered_cylinder(bm, 0.031, 0.042, 0.056, chamfer=0.0026, segments=28, matrix=xf_drum, mat_idx=0)
        for k in range(4):
            a_cap = math.radians(45.0 + 90.0 * k)
            local_b = Vector((0.020 * math.cos(a_cap), 0.020 * math.sin(a_cap), 0.056))
            _add_socket_bolt(
                bm,
                xf_drum @ local_b,
                tan_dir,
                bolt_r=0.0036,
                bolt_h=0.0024,
                mat_bolt=1,
                mat_recess=2,
            )

        # Opposite-side MoS2 bearing retainer cap (-tan cheek)
        cap_pos = a_pt - tan_dir * 0.055
        _add_chamfered_cylinder(
            bm,
            0.027,
            -0.016,
            0.0,
            chamfer=0.0025,
            segments=24,
            matrix=Matrix.Translation(cap_pos) @ act_rot,
            mat_idx=2,
        )

    return [finalize_mesh("ALR18_UpperWrapLugs", bm, m_list)]


def _build_upper_tube(name: str, p: ALRParams, mats: dict[str, Any]) -> Any:
    """Stout hard-anodized Ti structural barrel (r=0.036 m), reinforcement band & upper yoke."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Ti_Dark"],        # 0 (hard-anodized Ti barrel)
        mats["Mat_Alum_CNC"],       # 1 (forged yoke, gooseneck, upper clamp collar)
        mats["Mat_Steel_Brushed"],  # 2 (bolts & lower guide bushing)
        mats["Mat_MoS2_Pin"],       # 3 (hinge bushing sleeve)
        mats["Mat_Ti_Mid"],         # 4 (machined reinforcement band)
    ]
    e = p.clevis_axis_offset

    # Forged upper clevis yoke knuckle wrapping Anchor A at (0, 0, 0)
    pin_rot = Matrix.Rotation(math.radians(90.0), 4, "X")
    _add_chamfered_cylinder(bm, 0.026, -0.027, +0.027, chamfer=0.0032, segments=28, matrix=pin_rot, mat_idx=1)
    _add_chamfered_cylinder(bm, 0.0175, -0.029, +0.029, chamfer=0.0018, segments=24, matrix=pin_rot, mat_idx=3)

    # Machined angled gooseneck linking (0, 0, 0) -> (e, 0, upper_tube_start)
    neck_mid = (0.5 * e, 0.0, 0.5 * p.upper_tube_start + 0.008)
    neck_tilt = math.atan2(e, p.upper_tube_start)
    _add_box(
        bm,
        (0.045, 0.048, p.upper_tube_start + 0.030),
        neck_mid,
        rot_mat=Matrix.Rotation(neck_tilt, 4, "Y"),
        bevel=0.0040,
        bevel_segments=2,
        mat_idx=1,
    )

    # Stout hard-anodized Ti structural barrel along x = e, z in [upper_tube_start, upper_tube_end]
    m_axis = Matrix.Translation(Vector((e, 0.0, 0.0)))
    _add_chamfered_cylinder(
        bm, 0.036, p.upper_tube_start, p.upper_tube_end, chamfer=0.0032, segments=36, mat_idx=0, matrix=m_axis
    )

    # Upper machined CNC clamping collar with 6 recessed radial socket screws
    # (ends cleanly at 0.074 m so stowed MidSleeve wiper gland at 0.075 m kisses with 1 mm clearance)
    _add_chamfered_cylinder(
        bm,
        0.0425,
        p.upper_tube_start,
        p.upper_tube_start + 0.026,
        chamfer=0.0030,
        segments=36,
        mat_idx=1,
        matrix=m_axis,
    )
    _add_barrel_socket_screws(
        bm,
        0.0420,
        p.upper_tube_start + 0.013,
        count=6,
        bolt_r=0.0038,
        bolt_h=0.0024,
        matrix=m_axis,
        mat_bolt=2,
        mat_recess=0,
    )

    # Machined Ti reinforcement band with crisp double-step shoulder (distinct mid-barrel accent)
    z_band0 = p.upper_tube_start + 0.095
    _add_chamfered_cylinder(bm, 0.0395, z_band0, z_band0 + 0.034, chamfer=0.0025, segments=36, mat_idx=4, matrix=m_axis)
    _add_chamfered_cylinder(bm, 0.0412, z_band0 + 0.008, z_band0 + 0.026, chamfer=0.0020, segments=36, mat_idx=1, matrix=m_axis)

    # Lower brushed-stainless guide bushing collar
    _add_chamfered_cylinder(
        bm, 0.0395, p.upper_tube_end - 0.032, p.upper_tube_end, chamfer=0.0028, segments=36, mat_idx=2, matrix=m_axis
    )

    return finalize_mesh(name, bm, m_list)


def _build_mid_sleeve(name: str, p: ALRParams, mats: dict[str, Any]) -> Any:
    """Compact 11-rib corrugated stainless bellows sleeve, thin Kapton ring & clean Collar C.

    Origin sits at Collar C ``(0, 0, 0)``. Spans ``[-mid_sleeve_up, +mid_sleeve_down]`` along +Z.
    Shorter, punchier accordion collar than ALR-25, with zero inter-leg cross-tie bars.
    """
    bm = bmesh.new()
    m_list = [
        mats["Mat_Ti_Dark"],        # 0 (sliding barrel, clamp rings, wiper gland)
        mats["Mat_Steel_Brushed"],  # 1 (corrugated stainless bellows, bolts, lower seal)
        mats["Mat_Kapton_Gold"],    # 2 (single thin gold Kapton thermal ring)
        mats["Mat_Alum_CNC"],       # 3 (machined clamping flanges & forged Collar C)
        mats["Mat_MoS2_Pin"],       # 4 (Heim clevis pins)
    ]

    # Core dark-anodized Ti sliding sleeve spanning [-mid_sleeve_up, +mid_sleeve_down]
    _add_chamfered_cylinder(
        bm, 0.044, -p.mid_sleeve_up, +p.mid_sleeve_down, chamfer=0.0032, segments=36, mat_idx=0
    )

    # Upper machined CNC wiper gland collar + 6 radial socket screws
    _add_chamfered_cylinder(
        bm, 0.0495, -p.mid_sleeve_up, -p.mid_sleeve_up + 0.038, chamfer=0.0040, segments=36, mat_idx=3
    )
    _add_barrel_socket_screws(
        bm,
        0.0490,
        -p.mid_sleeve_up + 0.019,
        count=6,
        bolt_r=0.0040,
        bolt_h=0.0026,
        mat_bolt=1,
        mat_recess=0,
    )

    # Thin gold Kapton thermal ring (26 mm narrow band) directly capping the upper bellows clamp
    _add_chamfered_cylinder(bm, 0.0480, -0.244, -0.236, chamfer=0.0018, segments=36, mat_idx=0)
    _add_chamfered_cylinder(bm, 0.0468, -0.236, -0.210, chamfer=0.0016, segments=48, mat_idx=2)
    _add_chamfered_cylinder(bm, 0.0480, -0.210, -0.202, chamfer=0.0018, segments=36, mat_idx=0)

    # Upper machined aluminum bellows clamping flange + 6 micro clamping screws
    _add_chamfered_cylinder(bm, 0.0525, -0.202, -0.184, chamfer=0.0028, segments=40, mat_idx=3)
    _add_barrel_socket_screws(
        bm,
        0.0520,
        -0.193,
        count=6,
        bolt_r=0.0034,
        bolt_h=0.0022,
        mat_bolt=1,
        mat_recess=0,
    )

    # Compact corrugated stainless-steel bellows: tight 11-rib accordion collar (128 mm punchy span)
    n_ribs = 11
    z_b0, z_b1 = -0.184, -0.056
    samples_per_rib = 6
    bellows_prof: list[tuple[float, float]] = [(0.0445, z_b0)]
    total_samples = n_ribs * samples_per_rib
    for i in range(total_samples + 1):
        u = i / float(total_samples)
        z = z_b0 + (z_b1 - z_b0) * u
        wave = 0.5 - 0.5 * math.cos(2.0 * math.pi * n_ribs * u)
        # Crisp sharpened convolution ridges catching Cycles specular rim light
        r = 0.0450 + 0.0084 * (wave ** 0.80)
        bellows_prof.append((r, z))
    bellows_prof.append((0.0445, z_b1))
    _add_revolved_profile(bm, bellows_prof, segments=48, closed_loop=False, mat_idx=1)

    # Lower machined aluminum bellows clamping flange seating into Collar C
    _add_chamfered_cylinder(bm, 0.0525, -0.056, -0.042, chamfer=0.0026, segments=40, mat_idx=3)

    # Sturdy, clean forged Collar C boss at z = 0 (lighter & sleeker than ALR-25, NO cross-tie bar)
    _add_chamfered_cylinder(bm, 0.0535, -0.042, +0.042, chamfer=0.0048, segments=32, mat_idx=3)
    _add_barrel_socket_screws(
        bm,
        0.0530,
        0.0,
        count=4,
        phase_rad=math.radians(45.0),
        bolt_r=0.0042,
        bolt_h=0.0026,
        mat_bolt=1,
        mat_recess=0,
    )

    # Clean dark-titanium & brushed-stainless lower piston wiper gland (no gold below Collar C)
    _add_chamfered_cylinder(bm, 0.0475, +0.042, +0.078, chamfer=0.0032, segments=36, mat_idx=0)
    _add_chamfered_cylinder(bm, 0.0405, +0.076, +p.mid_sleeve_down + 0.010, chamfer=0.0030, segments=32, mat_idx=1)
    _add_chamfered_cylinder(bm, 0.0340, +p.mid_sleeve_down + 0.008, +p.mid_sleeve_down + 0.018, chamfer=0.0022, segments=32, mat_idx=0)

    # Outboard Heim clevis ears at (x = +collar_ear_n, y = +/-collar_ear_y, z = 0)
    for sign in (-1.0, 1.0):
        _add_box(
            bm,
            (0.036, 0.028, 0.042),
            (0.5 * p.collar_ear_n + 0.005, sign * (p.collar_ear_y - 0.013), 0.0),
            bevel=0.0032,
            bevel_segments=2,
            mat_idx=3,
        )
        for dz in (-0.0145, +0.0145):
            _add_box(
                bm,
                (0.032, 0.030, 0.0095),
                (p.collar_ear_n, sign * p.collar_ear_y, dz),
                bevel=0.0022,
                bevel_segments=2,
                mat_idx=0,
            )
        _add_chamfered_cylinder(
            bm,
            0.0076,
            -0.023,
            +0.023,
            chamfer=0.0014,
            segments=20,
            matrix=Matrix.Translation(Vector((p.collar_ear_n, sign * p.collar_ear_y, 0.0))),
            mat_idx=4,
        )

    return finalize_mesh(name, bm, m_list)


def _build_inner_piston(name: str, p: ALRParams, mats: dict[str, Any]) -> Any:
    """Bright mirror-chrome piston rod (r=0.027 m) into a machined stainless ankle yoke."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Chrome_Piston"],  # 0 (mirror-chrome piston rod)
        mats["Mat_Steel_Brushed"],  # 1 (machined stainless ankle yoke & bolts)
        mats["Mat_Ti_Mid"],         # 2 (captive titanium ankle ball-joint)
        mats["Mat_MoS2_Pin"],       # 3 (transverse ankle pin)
        mats["Mat_Ti_Dark"],        # 4 (stop collar & pin retainers)
    ]

    # Mirror-chrome inner piston rod spanning [-inner_rod_length, -0.056]
    _add_chamfered_cylinder(bm, 0.027, -p.inner_rod_length, -0.056, chamfer=0.0024, segments=36, mat_idx=0)

    # Machined dark-Ti lower stop collar with 4 radial socket screws
    _add_chamfered_cylinder(bm, 0.0365, -0.084, -0.055, chamfer=0.0032, segments=32, mat_idx=4)
    _add_barrel_socket_screws(
        bm,
        0.0360,
        -0.0695,
        count=4,
        phase_rad=math.radians(45.0),
        bolt_r=0.0034,
        bolt_h=0.0022,
        mat_bolt=1,
        mat_recess=4,
    )

    # Machined brushed-stainless ankle yoke embracing the spherical ball-joint at (0, 0, 0)
    _add_chamfered_cylinder(bm, 0.0335, -0.056, -0.035, chamfer=0.0032, segments=32, mat_idx=1)
    for sign in (-1.0, 1.0):
        _add_box(
            bm,
            (0.040, 0.013, 0.060),
            (0.0, sign * 0.034, -0.012),
            bevel=0.0028,
            bevel_segments=2,
            mat_idx=1,
        )

    # Transverse MoS2-lubricated ankle pin + dark-Ti retaining end-cap washers
    pin_rot = Matrix.Rotation(math.radians(90.0), 4, "X")
    _add_chamfered_cylinder(bm, 0.0096, -0.046, +0.046, chamfer=0.0016, segments=20, matrix=pin_rot, mat_idx=3)
    for sign in (-1.0, 1.0):
        z0 = sign * 0.0405
        z1 = sign * 0.0445
        _add_chamfered_cylinder(
            bm, 0.0138, min(z0, z1), max(z0, z1), chamfer=0.0012, segments=20, matrix=pin_rot, mat_idx=4
        )

    # Captive spherical titanium ankle ball-joint centered at exact Tip (0, 0, 0)
    _add_sphere(bm, 0.0305, (0.0, 0.0, 0.0), u_segments=32, v_segments=20, mat_idx=2)

    return finalize_mesh(name, bm, m_list)


def _build_brace_outer(name: str, p: ALRParams, mats: dict[str, Any]) -> Any:
    """Paired A-frame outer strut (r=0.016 m) w/ stepped machined mid-sleeve, locknut & Heim end."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Ti_Dark"],        # 0 (outer hard-anodized Ti tube)
        mats["Mat_Steel_Brushed"],  # 1 (threaded shank & wiper ring)
        mats["Mat_Ti_HeatTint"],    # 2 (lower spherical Ti Heim rod-end)
        mats["Mat_Alum_CNC"],       # 3 (hex locknut, stepped mid-sleeve & mouth collar)
    ]

    c_end = p.brace_clevis_end  # 0.044 m
    l_out = p.brace_outer_len   # 0.595 m

    # Spherical titanium Heim rod-end eye at origin (0, 0, 0)
    _add_sphere(bm, 0.0135, (0.0, 0.0, 0.0), u_segments=20, v_segments=14, mat_idx=2)
    _add_chamfered_cylinder(bm, 0.0102, 0.010, c_end + 0.006, chamfer=0.0016, segments=20, mat_idx=1)

    # Hex locknut + stepped transition shoulder
    _add_chamfered_cylinder(bm, 0.0190, c_end, c_end + 0.018, chamfer=0.0020, segments=6, mat_idx=3)

    # Outer dark-Ti barrel (r = 0.016 m)
    _add_chamfered_cylinder(bm, 0.0160, c_end + 0.016, c_end + l_out, chamfer=0.0024, segments=28, mat_idx=0)

    # Stepped machined mid-sleeve reinforcement collar (distinct dual-stepped CNC sleeve)
    z_mid0 = c_end + 0.175
    _add_chamfered_cylinder(bm, 0.0182, z_mid0, z_mid0 + 0.072, chamfer=0.0022, segments=28, mat_idx=3)
    _add_chamfered_cylinder(bm, 0.0196, z_mid0 + 0.016, z_mid0 + 0.056, chamfer=0.0020, segments=28, mat_idx=0)
    _add_chamfered_cylinder(bm, 0.0205, z_mid0 + 0.028, z_mid0 + 0.044, chamfer=0.0016, segments=6, mat_idx=3)

    # Stepped CNC & brushed-stainless mouth wiper gland collar
    _add_chamfered_cylinder(
        bm, 0.0195, c_end + l_out - 0.024, c_end + l_out + 0.005, chamfer=0.0024, segments=28, mat_idx=3
    )
    _add_chamfered_cylinder(
        bm, 0.0148, c_end + l_out + 0.003, c_end + l_out + 0.011, chamfer=0.0016, segments=24, mat_idx=1
    )

    return finalize_mesh(name, bm, m_list)


def _build_brace_inner(name: str, p: ALRParams, mats: dict[str, Any]) -> Any:
    """Paired A-frame inner chrome rod (r=0.0105 m) w/ locknut & spherical Ti Heim rod-end."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Chrome_Piston"],  # 0 (mirror-chrome inner rod)
        mats["Mat_Ti_Mid"],         # 1 (spherical titanium Heim rod-end at Collar C)
        mats["Mat_Alum_CNC"],       # 2 (hex locknut & collar shoulder)
    ]

    c_end = p.brace_clevis_end  # 0.044 m
    l_in = p.brace_inner_len    # 0.595 m

    _add_sphere(bm, 0.0130, (0.0, 0.0, 0.0), u_segments=20, v_segments=14, mat_idx=1)
    _add_chamfered_cylinder(bm, 0.0118, 0.010, c_end - 0.002, chamfer=0.0016, segments=20, mat_idx=2)
    # Hex locknut locking the Heim shank onto the chrome rod
    _add_chamfered_cylinder(bm, 0.0155, c_end - 0.004, c_end + 0.012, chamfer=0.0018, segments=6, mat_idx=2)
    _add_chamfered_cylinder(bm, 0.0105, c_end + 0.008, c_end + l_in, chamfer=0.0016, segments=24, mat_idx=0)

    return finalize_mesh(name, bm, m_list)


def _build_leg_parts(
    p: ALRParams,
    leg_idx: int,
    state: LegKinematics,
    mats: dict[str, Any],
) -> dict[str, Any]:
    """Build all animated leg & brace parts in canonical local coordinates for ``leg_idx``."""
    del state  # local-space parts are posed cleanly by pose_tier_rig across all frames
    prefix = f"ALR18_Leg{leg_idx}"
    return {
        "upper_tube": _build_upper_tube(f"{prefix}_UpperTube", p, mats),
        "mid_sleeve": _build_mid_sleeve(f"{prefix}_MidSleeve", p, mats),
        "inner_piston": _build_inner_piston(f"{prefix}_InnerPiston", p, mats),
        "brace1_outer": _build_brace_outer(f"{prefix}_Brace1Outer", p, mats),
        "brace1_inner": _build_brace_inner(f"{prefix}_Brace1Inner", p, mats),
        "brace2_outer": _build_brace_outer(f"{prefix}_Brace2Outer", p, mats),
        "brace2_inner": _build_brace_inner(f"{prefix}_Brace2Inner", p, mats),
    }


def build_hooks() -> TierGeometryHooks:
    """Return the canonical :class:`TierGeometryHooks` for ALR-18 'Phoenix'."""
    return TierGeometryHooks(
        build_slim_flange=_build_slim_flange,
        build_compact_pads=_build_compact_pads,
        build_upper_wrap_lugs=_build_upper_wrap_lugs,
        build_leg_parts=_build_leg_parts,
        leg_parts_in_local_space=True,
    )


def verify() -> dict[str, Any]:
    """Run full 3/4/6-leg × 101-frame + 0.70x..1.35x stroke verification for ALR-18 'Phoenix'."""
    return verify_tier_kinematics(
        ALR18_PARAMS,
        min_wall_clear_m=0.005,
        min_clevis_gap_m=0.04,
        min_rod_overlap_m=0.04,
        min_nozzle_clear_m=0.02,
        target_span_range=(4.20, 4.70),
        leg_counts=(3, 4, 6),
    )


def main(argv: list[str] | None = None) -> int:
    """Entrypoint: ``--test`` for offline kinematics check, default for Blender Cycles macro render."""
    args = list(sys.argv[1:] if argv is None else argv)
    if "--" in args:
        args = args[args.index("--") + 1 :]

    if "--test" in args:
        report = verify()
        s = report["summary"]
        print(f"PASS {report['name']} ({report['part_id']}, D={report['diameter_m']:.3f} m)")
        print(f"  Leg counts verified: {report['leg_counts_verified']} x 101 frames + 0.70x..1.35x stroke")
        print(
            f"  Stowed envelope:     OD {s['stowed_outer_diameter_m']:.3f} m | "
            f"Top Z {s['stowed_top_z_m']:.3f} m (tank H {ALR18_PARAMS.ref_tank_h:.2f} m)"
        )
        print(
            f"  Deployed spans:      Steep {s['steep_span_m']:.3f} m | "
            f"Nominal {s['nominal_span_m']:.3f} m | Wide {s['wide_span_m']:.3f} m"
        )
        print(
            f"  Belly clearance:     Steep {s['steep_belly_clearance_m']:.3f} m | "
            f"Nominal {s['nominal_belly_clearance_m']:.3f} m | Wide {s['wide_belly_clearance_m']:.3f} m"
        )
        print(
            f"  Clearances (min):    Wall +{s['min_wall_clearance_m']*1000:.1f} mm | "
            f"Nozzle(Wide) +{s['wide_nozzle_clearance_m']*1000:.1f} mm | "
            f"Clevis gap +{s['min_adjacent_clevis_gap_m']*1000:.1f} mm"
        )
        print(
            f"  Engagements (min):   Overall +{s['min_overall_rod_engagement_m']*1000:.1f} mm | "
            f"1.35x piston +{s['min_ext_135_rod_overlap_m']*1000:.1f} mm"
        )
        for n_legs, m in report["per_leg_count"].items():
            print(
                f"    [{n_legs}-leg] brace L: stowed={m['stowed_l_brace_m']:.3f}m "
                f"steep={m['steep_l_brace_m']:.3f}m nom={m['nominal_l_brace_m']:.3f}m "
                f"wide={m['wide_l_brace_m']:.3f}m | brace_ovlp={m['min_brace_overlap_m']*1000:.1f}mm "
                f"tail={m['min_brace_tail_clear_m']*1000:.1f}mm mouth={m['min_brace_mouth_clear_m']*1000:.1f}mm"
            )
        return 0

    if not HAS_BLENDER:
        print("Error: run with --test under .venv/bin/python, or invoke inside Blender 4.2 LTS.", file=sys.stderr)
        return 2

    # Always verify kinematics before rendering
    verify()

    from mods.OOPS_Parts.blender.tiers.common import render_tier_macro_suite

    render_tier_macro_suite(
        ALR18_SPEC,
        build_hooks(),
        out_dir=_REPO_ROOT / "mods/OOPS_Parts/blender/out/tier_alr18",
        final_sheet_path=_REPO_ROOT / "mods/OOPS_Parts/renders/blender_p4_alr18_macro.png",
        samples=64,
        threads=4,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
