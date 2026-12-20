"""Phase 4 tier definition, geometry builder & macro renderer for ALR-12 'Viking' (1.25 m).

Distinct structural design (matching ``spec_03_seven_size_family.jpg`` 1.25 m):
  - **Slim Flange:** CNC-ribbed low-profile 7075-T6 aluminum ring (72 mm tall) with visible
    perimeter CNC lightening cutouts, radial underside ribs, perimeter fasteners, and compact
    nozzle-facing lower A-frame clevises.
  - **Compact Rimless:** Flush curved CNC tank brackets (R = 0.625 m, 0.0 mm gap) with chamfered
    perimeter and recessed hex socket fasteners.
  - **Upper Wrap-Lugs:** Clean forged wrap-lugs (wrap_lug_h = 0.20 m) with central CNC stiffening
    rib, compact rotary drive housing, and MoS2-lubed stainless hinge pin.
  - **Sleek Single Telescoping Leg (NO corrugated bellows):** Dark-anodized titanium single upper
    tube (r = 0.026 m) -> smooth titanium MidSleeve featuring a prominent crinkled gold Kapton MLI
    band framed by twin thin stainless retaining clamps -> CNC Collar C with lateral Heim clevis
    ears and tapered chrome wiper seal -> gleaming mirror-chrome hydraulic piston (r = 0.0185 m)
    and crisp forged ankle clevis fork.
  - **Paired A-Frame Telescoping Side Braces:** Clean cylindrical outer sleeves (r = 0.0115 m) +
    mirror-chrome inner rods (r = 0.0075 m) with hex jam nuts and spherical Heim rod-ends.

Usage:
  Offline kinematics verification (pure Python, sandboxed):
      .venv/bin/python mods/OOPS_Parts/blender/tiers/alr12.py --test

  Headless Cycles macro render (Blender 4.2.9 LTS):
      /home/schau/.local/bin/blender --background --python-exit-code 1 \\
          --python mods/OOPS_Parts/blender/tiers/alr12.py
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
from typing import Any

# Ensure workspace root is importable whether run via .venv/bin/python or Blender --python
_REPO_ROOT = Path(__file__).resolve().parents[4]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from mods.OOPS_Parts.blender.kinematics import ALRParams, LegKinematics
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
# Engineering & Kinematic Specification (Pure Python)
# ---------------------------------------------------------------------------

ALR12_PARAMS = ALRParams(
    name="ALR-12 'Viking'",
    part_id="oops-alr-125",
    diameter=1.25,
    flange_h=0.072,
    flange_z_min=-0.015,
    flange_z_max=0.057,
    z_brace=0.028,
    wrap_lug_h=0.200,
    anchor_a_radial_offset=0.032,
    anchor_b_radial_offset=0.024,
    brace_az_deg=24.0,
    num_legs=4,
    leg_azimuths_deg=(45.0, 135.0, 225.0, 315.0),
    # Sleek single-tube telescoping leg geometry
    clevis_axis_offset=0.030,
    l_main_min=0.740,
    l_main_ext=1.160,
    # Stage 1: Upper Fixed Tube (dark-anodized Ti, r = 0.026 m)
    upper_tube_start=0.040,
    upper_tube_end=0.505,
    # Stage 2: Smooth Transition MidSleeve + Signature Gold Kapton Band + Collar C
    collar_s_min=0.400,
    collar_s_ext=0.720,
    mid_sleeve_up=0.335,
    mid_sleeve_down=0.085,
    collar_ear_y=0.048,
    collar_ear_n=0.010,
    # Stage 3: Mirror-Chrome Hydraulic Piston Rod (r = 0.0185 m)
    inner_rod_length=0.640,
    max_stroke_m=0.420,
    # Paired A-Frame Telescoping Side Braces (B1/B2 -> C1/C2)
    brace_clevis_end=0.036,
    brace_outer_len=0.450,
    brace_inner_len=0.450,
    # Footpad & stance geometry
    footpad_ankle_h=0.044,
    footpad_radius=0.135,
    steep_splay_deg=30.0,
    nominal_splay_deg=45.0,
    wide_splay_deg=60.0,
    # Reference 1.25 m craft context (FL-T400-class tank + Terrier-class vacuum bell)
    ref_tank_h=1.200,
    ref_nozzle_z=-0.400,
)

ALR12_SPEC = TierSpec(
    key="alr12",
    part_id="oops-alr-125",
    vab_title="ALR-12 'Viking' Articulated Landing Ring",
    short_name="ALR-12 'Viking'",
    subtitle="1.25m CNC SLIM FLANGE | KAPTON BAND | A-FRAME",
    params=ALR12_PARAMS,
    detail_scale=0.62,
    default_footpad="Footpad_1_Saucer",
    mass=0.18,
    cost=1550,
    entry_cost=5800,
    crash_tolerance=12.0,
    tech_required="landing",
    bulkhead_profile="size1",
    description=(
        "Engineered for classic 1.25 m Mun and Duna probes that are tired of pogo-sticking "
        "down crater walls on springy stock struts. The ALR-12 'Viking' trades bouncy wheel "
        "suspension for a CNC-ribbed 7075 aluminum ring, paired A-frame telescoping braces, "
        "and a prominent wrap of crinkled gold Kapton foil—officially rated for radiant heat "
        "rejection, unofficially proven to boost mission-control morale by 14 percent."
    ),
)


# ---------------------------------------------------------------------------
# Pure-Python Verification
# ---------------------------------------------------------------------------


def verify() -> dict[str, Any]:
    """Verify ALR-12 kinematics across 3, 4, and 6 legs (101 frames each) + 0.70x..1.35x stroke."""
    return verify_tier_kinematics(
        ALR12_PARAMS,
        min_wall_clear_m=0.008,
        min_clevis_gap_m=0.040,
        min_rod_overlap_m=0.040,
        min_nozzle_clear_m=0.025,
        target_span_range=(3.05, 3.45),
        leg_counts=(3, 4, 6),
    )


# ---------------------------------------------------------------------------
# Blender 4.2 Geometry Builders (ALR-12 'Viking' Distinct 1.25 m Hardware)
# ---------------------------------------------------------------------------


def _build_alr12_slim_flange(p: ALRParams, mats: dict[str, Any]) -> list[Any]:
    """CNC-ribbed low-profile 7075 aluminum ring with perimeter lightening pockets & lower clevises."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Alum_CNC"],       # 0: CNC-machined 7075 aluminum ring & ribs
        mats["Mat_Steel_Brushed"],  # 1: perimeter socket-head fasteners
        mats["Mat_Ti_HeatTint"],    # 2: nozzle-facing lower clevis lugs
        mats["Mat_MoS2_Pin"],       # 3: MoS2-lubricated hinge pins
        mats["Mat_Ti_Dark"],        # 4: recessed pocket backing, bolt counterbores & pin caps
    ]

    r_tank = p.radius              # 0.625 m
    r_out = p.r_b                  # 0.649 m
    r_belt = r_out - 0.008         # 0.641 m recessed CNC pocket floor along outer rim
    r_in = r_tank - 0.072          # 0.553 m crisp slim inner ring wall
    z_lo = p.flange_z_min          # -0.015 m
    z_hi = p.flange_z_max          # +0.057 m (72 mm total height)
    z_mid = p.flange_z_center      # +0.021 m

    # Sculpted slim flange profile with upper/lower outer rim rails framing a recessed CNC pocket belt
    # and a machined underside lightening channel
    profile = [
        (r_in, z_hi),
        (r_out - 0.005, z_hi),
        (r_out, z_hi - 0.006),
        (r_out, z_hi - 0.014),
        (r_belt, z_hi - 0.017),
        (r_belt, z_lo + 0.017),
        (r_out, z_lo + 0.014),
        (r_out, z_lo + 0.006),
        (r_out - 0.005, z_lo),
        (r_out - 0.022, z_lo),
        (r_out - 0.022, z_lo + 0.025),
        (r_in + 0.020, z_lo + 0.025),
        (r_in + 0.020, z_lo),
        (r_in, z_lo),
    ]
    _add_revolved_profile(bm, profile, segments=72, closed_loop=True, mat_idx=0)

    # Subtle dark-anodized shadow liner seated cleanly in the outer CNC pocket belt (no coplanar clash)
    _add_revolved_profile(
        bm,
        [
            (r_belt + 0.0004, z_lo + 0.018),
            (r_belt + 0.0012, z_lo + 0.019),
            (r_belt + 0.0012, z_hi - 0.019),
            (r_belt + 0.0004, z_hi - 0.018),
        ],
        segments=72,
        closed_loop=False,
        mat_idx=4,
    )

    # 24 vertical CNC lightening-pocket ribs spanning the outer belt between top & bottom rim rails
    num_ribs = 24
    rib_h = (z_hi - 0.013) - (z_lo + 0.013)
    rib_z = 0.5 * (z_lo + z_hi)
    rib_r = 0.5 * (r_belt + r_out) - 0.0006
    rib_depth = (r_out - r_belt) + 0.0020
    for i in range(num_ribs):
        ang = (2.0 * math.pi * i) / num_ribs
        ca, sa = math.cos(ang), math.sin(ang)
        rot_z = Matrix.Rotation(ang, 4, "Z")
        _add_box(
            bm,
            (rib_depth, 0.011, rib_h),
            (rib_r * ca, rib_r * sa, rib_z),
            rot_mat=rot_z,
            bevel=0.0014,
            mat_idx=0,
        )

    # 24 radial underside stiffening ribs dividing the lower channel into CNC lightening pockets
    r_web_mid = 0.5 * ((r_out - 0.021) + (r_in + 0.019))
    web_rad_len = (r_out - 0.021) - (r_in + 0.019) + 0.005
    for i in range(num_ribs):
        ang = (2.0 * math.pi * i) / num_ribs
        ca, sa = math.cos(ang), math.sin(ang)
        rot_z = Matrix.Rotation(ang, 4, "Z")
        _add_box(
            bm,
            (web_rad_len, 0.013, 0.024),
            (r_web_mid * ca, r_web_mid * sa, z_lo + 0.0125),
            rot_mat=rot_z,
            bevel=0.0016,
            mat_idx=0,
        )

    # Perimeter socket-head fasteners on top flange lip & outer CNC rib bosses (skip clevis stations)
    clevis_az_list: list[float] = []
    for az_deg in p.leg_azimuths_deg:
        for sign in (-1.0, 1.0):
            clevis_az_list.append((az_deg + sign * p.brace_az_deg) % 360.0)

    def _near_clevis(deg_val: float, tol_deg: float = 4.8) -> bool:
        for c_deg in clevis_az_list:
            d = abs(((deg_val - c_deg + 180.0) % 360.0) - 180.0)
            if d < tol_deg:
                return True
        return False

    for i in range(num_ribs):
        ang_deg = (360.0 * i) / num_ribs
        ang_top = math.radians(ang_deg + 7.5)
        ca_t, sa_t = math.cos(ang_top), math.sin(ang_top)
        _add_socket_bolt(
            bm,
            ((r_out - 0.012) * ca_t, (r_out - 0.012) * sa_t, z_hi),
            (0.0, 0.0, 1.0),
            bolt_r=0.0048,
            bolt_h=0.0030,
            mat_bolt=1,
            mat_recess=4,
        )
        if not _near_clevis(ang_deg):
            _add_radial_socket_bolt(
                bm,
                r_out - 0.0005,
                math.radians(ang_deg),
                z_mid,
                bolt_r=0.0044,
                bolt_h=0.0028,
                mat_bolt=1,
                mat_recess=4,
            )

    # Compact machined lower A-frame clevises seated cleanly on the slim flange at B1/B2 (Z = +0.028)
    for az_deg in p.leg_azimuths_deg:
        for sign in (-1.0, 1.0):
            b_az = math.radians(az_deg + sign * p.brace_az_deg)
            ca, sa = math.cos(b_az), math.sin(b_az)
            r_dir = Vector((ca, sa, 0.0))

            # Local machined reinforcement boss filling the outer belt behind each clevis
            _add_curved_plate(
                bm,
                r_belt - 0.004,
                r_out + 0.001,
                z_lo + 0.007,
                z_hi - 0.007,
                b_az,
                math.radians(3.4),
                arc_segments=6,
                bevel_edge=0.0016,
                mat_idx=0,
            )

            b_pt = Vector((p.r_b * ca, p.r_b * sa, p.z_brace))
            _add_clevis_lug_at(
                bm,
                b_pt,
                r_dir,
                cheek_gap=0.023,
                cheek_thick=0.009,
                cheek_depth=0.042,
                cheek_height=0.042,
                pin_radius=0.0070,
                mat_body=2,
                mat_pin=3,
                mat_collar=4,
            )

    return [finalize_mesh("ALR12_SlimFlange", bm, m_list)]


def _build_alr12_compact_pads(p: ALRParams, mats: dict[str, Any]) -> list[Any]:
    """Flush curved CNC tank brackets (R = 0.625 m, 0.0 mm gap) for Compact Rimless variant."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Alum_CNC"],       # 0: flush curved CNC tank mounting brackets
        mats["Mat_Steel_Brushed"],  # 1: recessed hex socket fasteners
        mats["Mat_Ti_HeatTint"],    # 2: backing gusset & nozzle-facing lower clevis
        mats["Mat_MoS2_Pin"],       # 3: MoS2 hinge pins
        mats["Mat_Ti_Dark"],        # 4: counterbore recesses & pin retainer caps
    ]

    for az_deg in p.leg_azimuths_deg:
        for sign in (-1.0, 1.0):
            b_az = math.radians(az_deg + sign * p.brace_az_deg)
            ca, sa = math.cos(b_az), math.sin(b_az)
            r_dir = Vector((ca, sa, 0.0))
            rot_z = Matrix.Rotation(b_az, 4, "Z")

            # Flush curved CNC saddle bracket hugging R = 0.625 m (zero overhang below Z = 0)
            _add_curved_plate(
                bm,
                p.radius - 0.024,
                p.radius + 0.0085,
                0.005,
                0.076,
                b_az,
                math.radians(4.8),
                arc_segments=10,
                bevel_edge=0.0016,
                mat_idx=0,
            )
            # Chamfered raised central boss supporting the clevis lug
            _add_curved_plate(
                bm,
                p.radius + 0.007,
                p.radius + 0.0115,
                0.010,
                0.070,
                b_az,
                math.radians(2.8),
                arc_segments=8,
                bevel_edge=0.0014,
                mat_idx=0,
            )

            # 4 recessed hex socket fasteners anchored through the bracket flanges
            for d_az in (-3.6, +3.6):
                for bz in (0.019, 0.062):
                    _add_radial_socket_bolt(
                        bm,
                        p.radius + 0.0082,
                        b_az + math.radians(d_az),
                        bz,
                        bolt_r=0.0046,
                        bolt_h=0.0028,
                        mat_bolt=1,
                        mat_recess=4,
                    )

            # Flush backing gusset strictly within bracket bounds
            spine_xz = [
                (p.radius - 0.012, 0.010),
                (p.radius + 0.0115, 0.010),
                (p.radius + 0.0115, 0.064),
                (p.radius - 0.012, 0.068),
            ]
            _add_extruded_xz_polygon(
                bm,
                spine_xz,
                -0.017,
                +0.017,
                matrix=rot_z,
                bevel=0.0020,
                bevel_segments=2,
                mat_idx=2,
            )

            # Twin beveled lower clevis ears centered at exact B1/B2 (Z = +0.028)
            b_pt = Vector((p.r_b * ca, p.r_b * sa, p.z_brace))
            _add_clevis_lug_at(
                bm,
                b_pt,
                r_dir,
                cheek_gap=0.023,
                cheek_thick=0.009,
                cheek_depth=0.038,
                cheek_height=0.040,
                pin_radius=0.0070,
                mat_body=2,
                mat_pin=3,
                mat_collar=4,
            )

        # Flush lower continuation skirt under each upper wrap-lug (stepped 2 mm under wrap saddle)
        u_az = math.radians(az_deg)
        _add_curved_plate(
            bm,
            p.radius - 0.024,
            p.radius + 0.009,
            0.005,
            0.100,
            u_az,
            math.radians(6.2),
            arc_segments=10,
            bevel_edge=0.0016,
            mat_idx=0,
        )
        for d_az in (-4.2, +4.2):
            _add_radial_socket_bolt(
                bm,
                p.radius + 0.0086,
                u_az + math.radians(d_az),
                0.028,
                bolt_r=0.0048,
                bolt_h=0.0029,
                mat_bolt=1,
                mat_recess=4,
            )

    return [finalize_mesh("ALR12_CompactRimless", bm, m_list)]


def _build_alr12_upper_wrap_lugs(p: ALRParams, mats: dict[str, Any]) -> list[Any]:
    """Forged 1.25 m wrap-lugs with central CNC stiffening rib, compact rotary drive & MoS2 pin."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Alum_CNC"],       # 0: contoured CNC wrap-saddle & stiffening rib
        mats["Mat_Steel_Brushed"],  # 1: structural socket fasteners
        mats["Mat_Ti_Dark"],        # 2: forged hinge cheeks, actuator drum & counterbores
        mats["Mat_MoS2_Pin"],       # 3: MoS2-lubed stainless hinge pin
    ]

    for az_deg in p.leg_azimuths_deg:
        az = math.radians(az_deg)
        ca, sa = math.cos(az), math.sin(az)
        r_dir = Vector((ca, sa, 0.0))
        tan_dir = Vector((-sa, ca, 0.0))
        up = Vector((0.0, 0.0, 1.0))
        rot_z = Matrix.Rotation(az, 4, "Z")

        # Contoured curved wrap-saddle hugging R = 0.625 m tank wall (0.0 mm gap; clears rotating knuckle)
        _add_curved_plate(
            bm,
            p.radius - 0.008,
            p.radius + 0.011,
            0.055,
            p.wrap_lug_h + 0.072,
            az,
            math.radians(6.6),
            arc_segments=12,
            bevel_edge=0.0016,
            mat_idx=0,
        )

        # Sculpted central CNC stiffening ribs below & above hinge pocket (clear of rotating knuckle)
        lower_rib_xz = [
            (p.radius + 0.008, 0.062),
            (p.radius + 0.022, 0.078),
            (p.radius + 0.025, p.wrap_lug_h - 0.036),
            (p.radius + 0.016, p.wrap_lug_h - 0.026),
            (p.radius + 0.008, p.wrap_lug_h - 0.026),
        ]
        _add_extruded_xz_polygon(
            bm,
            lower_rib_xz,
            -0.010,
            +0.010,
            matrix=rot_z,
            bevel=0.0018,
            bevel_segments=2,
            mat_idx=0,
        )
        upper_rib_xz = [
            (p.radius + 0.008, p.wrap_lug_h + 0.028),
            (p.radius + 0.022, p.wrap_lug_h + 0.032),
            (p.radius + 0.018, p.wrap_lug_h + 0.060),
            (p.radius + 0.008, p.wrap_lug_h + 0.066),
        ]
        _add_extruded_xz_polygon(
            bm,
            upper_rib_xz,
            -0.010,
            +0.010,
            matrix=rot_z,
            bevel=0.0018,
            bevel_segments=2,
            mat_idx=0,
        )

        # 6 recessed socket-head fasteners along wrap-saddle flanks
        for d_az in (-4.7, +4.7):
            for bz in (0.088, 0.168, 0.244):
                _add_radial_socket_bolt(
                    bm,
                    p.radius + 0.0106,
                    az + math.radians(d_az),
                    bz,
                    bolt_r=0.0050,
                    bolt_h=0.0030,
                    mat_bolt=1,
                    mat_recess=2,
                )

        # Forged twin hinge cheeks projecting to Anchor A (R_a = 0.657, Z = 0.200)
        a_pt = Vector((p.r_a * ca, p.r_a * sa, p.wrap_lug_h))
        _add_clevis_lug_at(
            bm,
            a_pt,
            r_dir,
            cheek_gap=0.046,
            cheek_thick=0.014,
            cheek_depth=0.062,
            cheek_height=0.068,
            pin_radius=0.0115,
            mat_body=2,
            mat_pin=3,
            mat_collar=0,
        )

        # Compact side-mounted brushless rotary drive housing (+tan cheek)
        act_rot = Matrix((up, r_dir, tan_dir)).transposed().to_4x4()
        drum_pos = a_pt + tan_dir * 0.043
        xf_drum = Matrix.Translation(drum_pos) @ act_rot
        _add_chamfered_cylinder(bm, 0.0275, 0.0, 0.032, chamfer=0.0028, segments=28, matrix=xf_drum, mat_idx=2)
        _add_chamfered_cylinder(bm, 0.0225, 0.030, 0.041, chamfer=0.0022, segments=28, matrix=xf_drum, mat_idx=0)
        for k in range(4):
            a_cap = math.radians(45.0 + 90.0 * k)
            local_b = Vector((0.0145 * math.cos(a_cap), 0.0145 * math.sin(a_cap), 0.041))
            _add_socket_bolt(
                bm,
                xf_drum @ local_b,
                tan_dir,
                bolt_r=0.0026,
                bolt_h=0.0018,
                mat_bolt=1,
                mat_recess=2,
            )

        # Opposite-side MoS2 bearing retainer cap (-tan cheek)
        cap_pos = a_pt - tan_dir * 0.043
        _add_chamfered_cylinder(
            bm,
            0.0205,
            -0.012,
            0.0,
            chamfer=0.0020,
            segments=24,
            matrix=Matrix.Translation(cap_pos) @ act_rot,
            mat_idx=2,
        )

    return [finalize_mesh("ALR12_UpperWrapLugs", bm, m_list)]


def _build_alr12_upper_tube(name: str, p: ALRParams, mats: dict[str, Any]) -> Any:
    """Sleek dark-anodized Ti single structural upper tube (r = 0.026 m) + forged upper clevis."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Ti_Dark"],        # 0: dark-anodized Ti structural tube
        mats["Mat_Alum_CNC"],       # 1: forged upper clevis fork & clamping ring
        mats["Mat_Steel_Brushed"],  # 2: socket screws & lower guide bushing
        mats["Mat_MoS2_Pin"],       # 3: hinge bearing sleeve
        mats["Mat_Ti_Mid"],         # 4: machined lower clamping band
    ]
    e = p.clevis_axis_offset  # 0.030 m

    # Machined upper clevis knuckle wrapping Anchor A at local (0, 0, 0)
    pin_rot = Matrix.Rotation(math.radians(90.0), 4, "X")
    _add_chamfered_cylinder(bm, 0.0195, -0.0215, +0.0215, chamfer=0.0024, segments=28, matrix=pin_rot, mat_idx=1)
    _add_chamfered_cylinder(bm, 0.0135, -0.0228, +0.0228, chamfer=0.0014, segments=24, matrix=pin_rot, mat_idx=3)

    # Clean tapered gooseneck fork linking Anchor A (0,0,0) -> (e, 0, upper_tube_start)
    neck_mid = (0.5 * e, 0.0, 0.5 * p.upper_tube_start + 0.005)
    neck_tilt = math.atan2(e, p.upper_tube_start)
    _add_box(
        bm,
        (0.033, 0.037, p.upper_tube_start + 0.022),
        neck_mid,
        rot_mat=Matrix.Rotation(neck_tilt, 4, "Y"),
        bevel=0.0030,
        bevel_segments=2,
        mat_idx=1,
    )

    # Sleek dark-anodized Ti single structural tube along x = e, z in [upper_tube_start, upper_tube_end]
    m_axis = Matrix.Translation(Vector((e, 0.0, 0.0)))
    _add_chamfered_cylinder(
        bm, 0.0260, p.upper_tube_start, p.upper_tube_end, chamfer=0.0025, segments=36, mat_idx=0, matrix=m_axis
    )
    # Machined CNC upper clamping collar (ends at 0.062 m, 3 mm clear of MidSleeve when stowed at 0.065 m)
    _add_chamfered_cylinder(
        bm,
        0.0308,
        p.upper_tube_start,
        p.upper_tube_start + 0.022,
        chamfer=0.0024,
        segments=36,
        mat_idx=1,
        matrix=m_axis,
    )
    _add_barrel_socket_screws(
        bm,
        0.0304,
        p.upper_tube_start + 0.011,
        count=6,
        bolt_r=0.0028,
        bolt_h=0.0019,
        matrix=m_axis,
        mat_bolt=2,
        mat_recess=0,
    )
    # Clean machined titanium clamping ring near lower visible half of UpperTube (rides cleanly inside MidSleeve)
    _add_chamfered_cylinder(
        bm,
        0.0286,
        p.upper_tube_start + 0.300,
        p.upper_tube_start + 0.325,
        chamfer=0.0020,
        segments=36,
        mat_idx=4,
        matrix=m_axis,
    )
    # Lower brushed-stainless guide bushing collar inside MidSleeve
    _add_chamfered_cylinder(
        bm,
        0.0282,
        p.upper_tube_end - 0.026,
        p.upper_tube_end,
        chamfer=0.0022,
        segments=36,
        mat_idx=2,
        matrix=m_axis,
    )

    return finalize_mesh(name, bm, m_list)


def _build_alr12_mid_sleeve(name: str, p: ALRParams, mats: dict[str, Any]) -> Any:
    """Smooth Ti transition sleeve + prominent crinkled gold Kapton MLI band + Collar C (NO bellows!).

    Origin sits at Collar C ``(0, 0, 0)``. Spans ``[-mid_sleeve_up, +mid_sleeve_down]`` along +Z.
    """
    bm = bmesh.new()
    m_list = [
        mats["Mat_Ti_Dark"],        # 0: smooth dark-anodized Ti transition barrel
        mats["Mat_Steel_Brushed"],  # 1: twin thin stainless Kapton retaining clamps & wiper seal
        mats["Mat_Kapton_Gold"],    # 2: prominent crinkled gold Kapton MLI band (1.25 m hallmark!)
        mats["Mat_Alum_CNC"],       # 3: CNC upper gland & Collar C boss
        mats["Mat_MoS2_Pin"],       # 4: lateral Heim clevis pins
        mats["Mat_Ti_Mid"],         # 5: satin Ti lower transition taper
        mats["Mat_Chrome_Piston"],  # 6: mirror-chrome piston wiper lip
    ]

    # Smooth machined dark-anodized Ti barrel cleanly telescoping over UpperTube (r = 0.026)
    _add_chamfered_cylinder(
        bm, 0.0320, -p.mid_sleeve_up, +p.mid_sleeve_down, chamfer=0.0026, segments=36, mat_idx=0
    )

    # Upper machined CNC wiper gland collar + 6 radial socket screws
    _add_chamfered_cylinder(
        bm, 0.0365, -p.mid_sleeve_up, -p.mid_sleeve_up + 0.030, chamfer=0.0030, segments=36, mat_idx=3
    )
    _add_barrel_socket_screws(
        bm,
        0.0361,
        -p.mid_sleeve_up + 0.015,
        count=6,
        bolt_r=0.0031,
        bolt_h=0.0020,
        mat_bolt=1,
        mat_recess=0,
    )

    # Signature 1.25 m crinkled gold Kapton MLI thermal band (z in [-0.205, -0.105], 100 mm span)
    # Smooth wrapped foil silhouette (NO accordion bellows!) framed by twin thin stainless retaining clamps
    z_k0, z_k1 = -0.205, -0.105
    # Upper thin stainless retaining clamp band + micro pinch-lug
    _add_chamfered_cylinder(bm, 0.0362, z_k0 - 0.010, z_k0 + 0.001, chamfer=0.0016, segments=40, mat_idx=1)
    _add_box(bm, (0.008, 0.010, 0.008), (0.0365, 0.0, z_k0 - 0.0045), bevel=0.0012, mat_idx=3)

    # Gold Kapton MLI wrap with subtle foil-tape edge bevels (smooth cylinder with gentle wrap fullness)
    kapton_prof = [
        (0.0320, z_k0),
        (0.0346, z_k0 + 0.004),
        (0.0352, z_k0 + 0.022),
        (0.0348, z_k0 + 0.050),
        (0.0353, z_k0 + 0.078),
        (0.0346, z_k1 - 0.004),
        (0.0320, z_k1),
    ]
    _add_revolved_profile(bm, kapton_prof, segments=48, closed_loop=False, mat_idx=2)

    # Lower thin stainless retaining clamp band + micro pinch-lug
    _add_chamfered_cylinder(bm, 0.0362, z_k1 - 0.001, z_k1 + 0.010, chamfer=0.0016, segments=40, mat_idx=1)
    _add_box(bm, (0.008, 0.010, 0.008), (0.0365, 0.0, z_k1 + 0.0045), bevel=0.0012, mat_idx=3)

    # Clean smooth satin-Ti transition collar tapering smoothly into Collar C (zero bellows!)
    taper_prof = [
        (0.0320, z_k1 + 0.009),
        (0.0338, z_k1 + 0.016),
        (0.0348, -0.052),
        (0.0385, -0.036),
        (0.0320, -0.034),
    ]
    _add_revolved_profile(bm, taper_prof, segments=36, closed_loop=False, mat_idx=5)

    # Clean CNC Collar C boss at z = 0 + 4 radial socket screws
    _add_chamfered_cylinder(bm, 0.0405, -0.036, +0.036, chamfer=0.0038, segments=36, mat_idx=3)
    _add_barrel_socket_screws(
        bm,
        0.0401,
        0.0,
        count=4,
        phase_rad=math.radians(45.0),
        bolt_r=0.0032,
        bolt_h=0.0020,
        mat_bolt=1,
        mat_recess=0,
    )

    # Tapered lower wiper housing & bright chrome wiper seal hugging InnerPiston (r = 0.0185 m)
    lower_gland_prof = [
        (0.0320, +0.035),
        (0.0360, +0.038),
        (0.0355, +0.056),
        (0.0295, +0.072),
        (0.0260, +p.mid_sleeve_down),
        (0.0195, +p.mid_sleeve_down),
    ]
    _add_revolved_profile(bm, lower_gland_prof, segments=36, closed_loop=False, mat_idx=0)
    # Brushed stainless gland nut + gleaming chrome wiper seal ring
    _add_chamfered_cylinder(
        bm, 0.0272, +p.mid_sleeve_down - 0.014, +p.mid_sleeve_down + 0.004, chamfer=0.0020, segments=32, mat_idx=1
    )
    _add_chamfered_cylinder(
        bm, 0.0222, +p.mid_sleeve_down + 0.003, +p.mid_sleeve_down + 0.012, chamfer=0.0018, segments=32, mat_idx=6
    )

    # Twin lateral Heim-joint clevis ears at (x = +collar_ear_n, y = +/-collar_ear_y, z = 0)
    for sign in (-1.0, 1.0):
        _add_box(
            bm,
            (0.029, 0.024, 0.036),
            (0.5 * p.collar_ear_n + 0.004, sign * (p.collar_ear_y - 0.011), 0.0),
            bevel=0.0026,
            bevel_segments=2,
            mat_idx=3,
        )
        for dz in (-0.0125, +0.0125):
            _add_box(
                bm,
                (0.026, 0.024, 0.008),
                (p.collar_ear_n, sign * p.collar_ear_y, dz),
                bevel=0.0018,
                bevel_segments=2,
                mat_idx=0,
            )
        _add_chamfered_cylinder(
            bm,
            0.0062,
            -0.020,
            +0.020,
            chamfer=0.0012,
            segments=20,
            matrix=Matrix.Translation(Vector((p.collar_ear_n, sign * p.collar_ear_y, 0.0))),
            mat_idx=4,
        )

    return finalize_mesh(name, bm, m_list)


def _build_alr12_inner_piston(name: str, p: ALRParams, mats: dict[str, Any]) -> Any:
    """Mirror-chrome hydraulic piston rod (r = 0.0185 m) + forged stainless ankle clevis fork."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Chrome_Piston"],  # 0: mirror-chrome piston rod
        mats["Mat_Steel_Brushed"],  # 1: forged stainless ankle clevis fork & screws
        mats["Mat_Ti_Mid"],         # 2: captive spherical ankle ball-joint
        mats["Mat_MoS2_Pin"],       # 3: transverse MoS2 ankle pin
        mats["Mat_Ti_Dark"],        # 4: lower stop collar & pin retainer washers
    ]

    # Mirror-chrome hydraulic piston rod extending upward to -inner_rod_length
    _add_chamfered_cylinder(bm, 0.0185, -p.inner_rod_length, -0.044, chamfer=0.0018, segments=36, mat_idx=0)

    # Compact dark-Ti lower stop collar with 4 recessed radial socket screws
    _add_chamfered_cylinder(bm, 0.0248, -0.066, -0.042, chamfer=0.0024, segments=32, mat_idx=4)
    _add_barrel_socket_screws(
        bm,
        0.0245,
        -0.054,
        count=4,
        phase_rad=math.radians(45.0),
        bolt_r=0.0026,
        bolt_h=0.0018,
        mat_bolt=1,
        mat_recess=4,
    )

    # Forged stainless ankle clevis fork embracing the scaled Footpad_1_Saucer ball-joint at (0, 0, 0)
    _add_chamfered_cylinder(bm, 0.0235, -0.044, -0.026, chamfer=0.0026, segments=32, mat_idx=1)
    for sign in (-1.0, 1.0):
        _add_box(
            bm,
            (0.031, 0.0095, 0.046),
            (0.0, sign * 0.0255, -0.010),
            bevel=0.0022,
            bevel_segments=2,
            mat_idx=1,
        )

    # Transverse MoS2-lubricated ankle pin + dark-Ti retaining end-cap washers
    pin_rot = Matrix.Rotation(math.radians(90.0), 4, "X")
    _add_chamfered_cylinder(bm, 0.0074, -0.0355, +0.0355, chamfer=0.0014, segments=20, matrix=pin_rot, mat_idx=3)
    for sign in (-1.0, 1.0):
        z0 = sign * 0.0305
        z1 = sign * 0.0340
        _add_chamfered_cylinder(
            bm, 0.0105, min(z0, z1), max(z0, z1), chamfer=0.0010, segments=20, matrix=pin_rot, mat_idx=4
        )

    # Captive spherical titanium ankle ball-joint centered at exact Tip (0, 0, 0)
    _add_sphere(bm, 0.0225, (0.0, 0.0, 0.0), u_segments=28, v_segments=18, mat_idx=2)

    return finalize_mesh(name, bm, m_list)


def _build_alr12_brace_outer(name: str, p: ALRParams, mats: dict[str, Any]) -> Any:
    """Paired A-frame outer telescoping sleeve (r = 0.0115 m) with hex jam nut & Heim rod-end at B."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Ti_Dark"],        # 0: dark-anodized Ti outer sleeve
        mats["Mat_Steel_Brushed"],  # 1: threaded rod-end shank & mouth wiper seal
        mats["Mat_Ti_HeatTint"],    # 2: lower Heim rod-end near engine plume
        mats["Mat_Alum_CNC"],       # 3: hex jam nut & mouth collar
    ]

    c_end = p.brace_clevis_end  # 0.036 m
    l_out = p.brace_outer_len   # 0.450 m

    # Spherical Heim rod-end eye seated cleanly inside lower B1/B2 clevis (cheek_gap = 0.023 m)
    _add_sphere(bm, 0.0104, (0.0, 0.0, 0.0), u_segments=20, v_segments=14, mat_idx=2)
    _add_chamfered_cylinder(bm, 0.0078, 0.008, c_end + 0.006, chamfer=0.0012, segments=20, mat_idx=1)

    # Crisp 6-sided CNC hex jam nut at sleeve shoulder
    _add_chamfered_cylinder(bm, 0.0145, c_end - 0.002, c_end + 0.014, chamfer=0.0016, segments=6, mat_idx=3)

    # Clean cylindrical dark-Ti outer sleeve (r = 0.0115 m)
    _add_chamfered_cylinder(bm, 0.0115, c_end + 0.012, c_end + l_out, chamfer=0.0018, segments=28, mat_idx=0)

    # Crisp CNC collar & brushed-stainless wiper lip at sleeve mouth
    _add_chamfered_cylinder(
        bm, 0.0142, c_end + l_out - 0.020, c_end + l_out + 0.004, chamfer=0.0020, segments=28, mat_idx=3
    )
    _add_chamfered_cylinder(
        bm, 0.0102, c_end + l_out + 0.003, c_end + l_out + 0.010, chamfer=0.0014, segments=24, mat_idx=1
    )

    return finalize_mesh(name, bm, m_list)


def _build_alr12_brace_inner(name: str, p: ALRParams, mats: dict[str, Any]) -> Any:
    """Paired A-frame inner telescoping rod (r = 0.0075 m) with hex jam nut & Heim rod-end at C."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Steel_Brushed"],  # 0: brushed stainless inner telescoping rod & Heim eye
        mats["Mat_Alum_CNC"],       # 1: hex jam nut & threaded shoulder
        mats["Mat_Chrome_Piston"],  # 2: polished sliding rod barrel
    ]

    c_end = p.brace_clevis_end  # 0.036 m
    l_in = p.brace_inner_len    # 0.450 m

    # Spherical Heim rod-end eye seated cleanly inside Collar C clevis ears
    _add_sphere(bm, 0.0098, (0.0, 0.0, 0.0), u_segments=20, v_segments=14, mat_idx=0)
    _add_chamfered_cylinder(bm, 0.0080, 0.007, c_end + 0.004, chamfer=0.0012, segments=20, mat_idx=0)
    # Crisp 6-sided CNC hex jam nut
    _add_chamfered_cylinder(bm, 0.0115, c_end - 0.006, c_end + 0.008, chamfer=0.0014, segments=6, mat_idx=1)
    # Brushed/polished inner telescoping rod (r = 0.0075 m)
    _add_chamfered_cylinder(bm, 0.0075, c_end + 0.006, c_end + l_in, chamfer=0.0012, segments=24, mat_idx=0)

    return finalize_mesh(name, bm, m_list)


def _build_alr12_leg_parts(
    p: ALRParams,
    leg_idx: int,
    state: LegKinematics,
    mats: dict[str, Any],
) -> dict[str, Any]:
    del state  # Canonical local-space meshes posed cleanly by pose_tier_rig
    prefix = f"ALR12_Leg{leg_idx}"
    return {
        "upper_tube": _build_alr12_upper_tube(f"{prefix}_UpperTube", p, mats),
        "mid_sleeve": _build_alr12_mid_sleeve(f"{prefix}_MidSleeve", p, mats),
        "inner_piston": _build_alr12_inner_piston(f"{prefix}_InnerPiston", p, mats),
        "brace1_outer": _build_alr12_brace_outer(f"{prefix}_Brace1_Outer", p, mats),
        "brace1_inner": _build_alr12_brace_inner(f"{prefix}_Brace1_Inner", p, mats),
        "brace2_outer": _build_alr12_brace_outer(f"{prefix}_Brace2_Outer", p, mats),
        "brace2_inner": _build_alr12_brace_inner(f"{prefix}_Brace2_Inner", p, mats),
    }


def build_hooks() -> TierGeometryHooks:
    """Return the :class:`TierGeometryHooks` implementation for ALR-12 'Viking'."""
    return TierGeometryHooks(
        build_slim_flange=_build_alr12_slim_flange,
        build_compact_pads=_build_alr12_compact_pads,
        build_upper_wrap_lugs=_build_alr12_upper_wrap_lugs,
        build_leg_parts=_build_alr12_leg_parts,
        leg_parts_in_local_space=True,
    )


# ---------------------------------------------------------------------------
# CLI Entrypoint (--test pure Python vs Blender Cycles macro suite)
# ---------------------------------------------------------------------------


def _parse_cli_args(argv: list[str]) -> argparse.Namespace:
    if "--" in argv:
        cli_args = argv[argv.index("--") + 1 :]
    elif HAS_BLENDER:
        cli_args = []
    else:
        cli_args = argv[1:]
    parser = argparse.ArgumentParser(description="ALR-12 'Viking' (1.25 m) verification & Cycles macro renderer.")
    parser.add_argument("--test", action="store_true", help="Run pure-Python kinematics verification and exit.")
    parser.add_argument("--samples", type=int, default=64, help="Cycles CPU sample count per panel.")
    parser.add_argument("--threads", type=int, default=4, help="Fixed Cycles CPU thread count.")
    parser.add_argument("--out-dir", type=str, default="mods/OOPS_Parts/blender/out/tier_alr12")
    parser.add_argument("--sheet", type=str, default="mods/OOPS_Parts/renders/blender_p4_alr12_macro.png")
    return parser.parse_args(cli_args)


def main() -> int:
    args = _parse_cli_args(sys.argv)
    report = verify()

    if args.test or not HAS_BLENDER:
        print(json.dumps(report["summary"], indent=2))
        for n_legs, m in report["per_leg_count"].items():
            print(
                f"[PASS] {ALR12_SPEC.short_name} ({n_legs}-leg): "
                f"stowed_OD={m['stowed_outer_diameter_m']:.3f}m, "
                f"stowed_Z={m['stowed_top_z_m']:.3f}m, "
                f"steep_span={m['steep_span_m']:.3f}m, "
                f"nom_span={m['nominal_span_m']:.3f}m, "
                f"wide_span={m['wide_span_m']:.3f}m, "
                f"wide_noz_clr={m['wide_nozzle_clearance_m']*1000:.1f}mm, "
                f"wall_clr={m['min_wall_clearance_m']*1000:.1f}mm, "
                f"clevis_gap={m['adjacent_clevis_gap_m']*1000:.1f}mm, "
                f"min_rod_ov={m['min_overall_rod_engagement_m']*1000:.1f}mm, "
                f"ext135_ov={m['ext_135_rod_overlap_m']*1000:.1f}mm"
            )
        if not args.test and not HAS_BLENDER:
            print("Note: bpy not available; ran kinematics verification only.", file=sys.stderr)
        return 0

    out_dir = Path(args.out_dir)
    if not out_dir.is_absolute():
        out_dir = _REPO_ROOT / out_dir
    sheet_path = Path(args.sheet)
    if not sheet_path.is_absolute():
        sheet_path = _REPO_ROOT / sheet_path

    render_tier_macro_suite(
        ALR12_SPEC,
        build_hooks(),
        out_dir=out_dir,
        final_sheet_path=sheet_path,
        samples=args.samples,
        threads=args.threads,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
