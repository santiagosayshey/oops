"""ALR-06 'Surveyor' (0.625 m) — Precision probe-scale articulated landing ring tier.

Distinct structural character matching ``spec_03_seven_size_family.jpg`` (0.625 m):
  - Wafer-thin CNC precision rim (42 mm tall) with underside radial lightening pockets,
    crisp perimeter chamfers, dainty micro-fasteners, and compact forged lower clevises.
  - Delicate flush curved CNC mounting pads on ``CompactRimless`` (0.0 mm gap on R=0.3125 m).
  - Miniature forged upper wrap-lugs hugging the 0.625 m probe bus with micro-actuator drums.
  - Bare slender single-tube telescoping legs (ZERO bellows, ZERO Kapton band): dark
    hard-anodized titanium upper tube, sleek close-fitting telescoping mid tube with a
    minimal precision CNC slip-collar & lateral Heim ears at Collar C, and a slender
    mirror-chrome inner piston rod terminating in a crisp stainless ankle fork & ball-joint.
  - Fine slender telescoping V-bracing pushrods with dainty spherical titanium Heim rod-ends.

Usage:
  Offline kinematics verification (sandboxed):
      .venv/bin/python mods/OOPS_Parts/blender/tiers/alr06.py --test

  Headless Blender 4.2 LTS Cycles 2x2 macro sheet render:
      /home/schau/.local/bin/blender --background --python-exit-code 1 \\
          --python mods/OOPS_Parts/blender/tiers/alr06.py
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
from typing import Any

# Ensure repo root is importable under both `.venv/bin/python` and headless Blender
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
else:  # pragma: no cover - offline pure-Python mode
    bmesh = None  # type: ignore[assignment]
    Matrix = None  # type: ignore[assignment]
    Vector = None  # type: ignore[assignment]


# ---------------------------------------------------------------------------
# Parametric Engineering & VAB Specification (Pure Python)
# ---------------------------------------------------------------------------

ALR06_PARAMS = ALRParams(
    name="ALR-06 'Surveyor'",
    part_id="oops-alr-0625",
    diameter=0.625,
    flange_h=0.042,
    flange_z_min=-0.010,
    flange_z_max=0.032,
    z_brace=0.014,
    wrap_lug_h=0.122,
    anchor_a_radial_offset=0.018,  # R_a = 0.3305 m
    anchor_b_radial_offset=0.014,  # R_b = 0.3265 m
    brace_az_deg=24.0,
    num_legs=4,
    leg_azimuths_deg=(45.0, 135.0, 225.0, 315.0),
    # Slender 2-stage probe leg (stowed vertical flush inside 0.625 m fairing envelope)
    clevis_axis_offset=0.022,  # Stowed leg centerline at R + 0.040 m (+15 mm sole wall clearance)
    l_main_min=0.440,          # Stowed top Z = 0.122 + 0.440 + 0.075 = 0.637 m (< 0.72 m tank)
    l_main_ext=0.700,          # Wide 60 deg span = 1.85 m, nominal 45 deg = 1.62 m
    upper_tube_start=0.024,
    upper_tube_end=0.285,
    collar_s_min=0.245,        # Collar C stowed (mid spans [0.045, 0.290] -> 5mm clear of collar & u1!)
    collar_s_ext=0.435,        # Collar C deployed (~62% down leg, matching spec_03)
    mid_sleeve_up=0.200,       # Sleek close-fitting telescoping mid tube above Collar C
    mid_sleeve_down=0.045,     # Compact lower wiper gland below Collar C
    collar_ear_y=0.024,        # Dainty lateral Heim ear offset +/-y
    collar_ear_n=0.006,        # Slight outward radial stand-off for clevis ears
    inner_rod_length=0.390,    # 86 mm engagement at 1.35x stroke; 5 mm rod-tail clear stowed
    max_stroke_m=0.24,         # Independent leg-length stroke (0.70x..1.35x)
    # Fine slender telescoping V-bracing pushrods
    brace_clevis_end=0.018,
    brace_outer_len=0.280,
    brace_inner_len=0.280,
    # Probe-scale #1 Ribbed Saucer footpad
    footpad_ankle_h=0.025,
    footpad_radius=0.075,
    # Stance angles
    steep_splay_deg=30.0,
    nominal_splay_deg=45.0,
    wide_splay_deg=60.0,
    # Reference 0.625 m probe tank & Spark-class vacuum bell
    ref_tank_h=0.72,
    ref_nozzle_z=-0.24,
)

ALR06_DESCRIPTION = (
    "Precision-machined landing jewelry for tiny unmanned probes that have grown tired of "
    "bouncing straight back into Mun orbit on spring-loaded toothpicks. Features a wafer-thin "
    "CNC rim, bare slender titanium legs, and fine V-bracing pushrods that fold flush inside "
    "a 0.625 m fairing—all for less mass than Jeb's emergency snack pouch."
)

ALR06_SPEC = TierSpec(
    key="alr06",
    part_id="oops-alr-0625",
    vab_title="ALR-06 'Surveyor' Articulated Landing Ring",
    short_name="ALR-06 'Surveyor'",
    subtitle="0.625m SLIM PRECISION RIM | BARE SLENDER TI LEG | FINE V-RODS",
    params=ALR06_PARAMS,
    detail_scale=0.42,
    default_footpad="Footpad_1_Saucer",
    mass=0.06,
    cost=950,
    entry_cost=3600,
    crash_tolerance=12.0,
    tech_required="landing",
    bulkhead_profile="size0",
    description=ALR06_DESCRIPTION,
)


# ---------------------------------------------------------------------------
# Pure-Python Kinematics Verification
# ---------------------------------------------------------------------------


def verify() -> dict[str, Any]:
    """Verify ALR-06 kinematics across 3, 4, and 6 legs x 101 frames + 0.70x..1.35x stroke."""
    return verify_tier_kinematics(
        ALR06_PARAMS,
        min_wall_clear_m=0.005,
        min_clevis_gap_m=0.040,
        min_rod_overlap_m=0.040,
        min_nozzle_clear_m=0.020,
        target_span_range=(1.55, 1.90),
        leg_counts=(3, 4, 6),
    )


# ---------------------------------------------------------------------------
# Bespoke Blender 4.2 Geometry Builders (0.625 m Precision Probe Hardware)
# ---------------------------------------------------------------------------


def _require_blender_helpers() -> dict[str, Any]:
    if not HAS_BLENDER:
        raise RuntimeError("ALR-06 geometry builders require Blender 4.2 LTS.")
    from mods.OOPS_Parts.blender.alr_builder import (
        _add_box,
        _add_chamfered_cylinder,
        _add_curved_plate,
        _add_cylinder,
        _add_extruded_xz_polygon,
        _add_revolved_profile,
        _add_sphere,
        _basis_from_normal,
    )

    return {
        "basis_from_normal": _basis_from_normal,
        "box": _add_box,
        "chamfer_cyl": _add_chamfered_cylinder,
        "curved_plate": _add_curved_plate,
        "cyl": _add_cylinder,
        "extrude_xz": _add_extruded_xz_polygon,
        "revolve": _add_revolved_profile,
        "sphere": _add_sphere,
    }


def _add_micro_socket_bolt(
    bm: Any,
    h: dict[str, Any],
    pos: Any,
    normal_dir: Any,
    *,
    bolt_r: float = 0.0026,
    bolt_h: float = 0.0016,
    mat_bolt: int = 1,
    mat_recess: int = 2,
) -> None:
    """Proportionally scaled micro socket-head cap screw (avoids ALR-25 fixed-mm counterbore overlap)."""
    p_vec = Vector(pos)
    n_vec = Vector(normal_dir).normalized()
    xf = Matrix.Translation(p_vec) @ h["basis_from_normal"](n_vec)

    cb_r = bolt_r * 1.42
    cb_ch = (cb_r - bolt_r * 1.06) * 0.35
    cb_h = bolt_h * 0.30
    z_embed = -bolt_h * 0.12

    # Clean scaled counterbore seat ring flush on mounting surface
    h["revolve"](
        bm,
        [
            (bolt_r * 0.90, z_embed),
            (cb_r, z_embed),
            (cb_r, cb_h * 0.78),
            (cb_r - cb_ch, cb_h),
            (bolt_r * 1.04, cb_h),
            (bolt_r * 1.04, bolt_h * 0.04),
        ],
        segments=14,
        closed_loop=True,
        mat_idx=mat_recess,
        matrix=xf,
    )
    # Chamfered cylindrical micro socket-head cap
    h["chamfer_cyl"](
        bm,
        bolt_r,
        bolt_h * 0.04,
        bolt_h,
        chamfer=min(bolt_r * 0.20, bolt_h * 0.25),
        segments=14,
        mat_idx=mat_bolt,
        matrix=xf,
    )
    # Crisp dark hexagonal Allen socket recess on bolt crown
    h["cyl"](
        bm,
        bolt_r * 0.54,
        bolt_r * 0.50,
        bolt_h * 0.85,
        bolt_h * 1.08,
        segments=6,
        matrix=xf,
        mat_idx=mat_recess,
    )


def _add_micro_radial_bolt(
    bm: Any,
    h: dict[str, Any],
    radius: float,
    az_rad: float,
    z: float,
    *,
    bolt_r: float = 0.0026,
    bolt_h: float = 0.0016,
    mat_bolt: int = 1,
    mat_recess: int = 2,
) -> None:
    ca, sa = math.cos(az_rad), math.sin(az_rad)
    _add_micro_socket_bolt(
        bm,
        h,
        Vector((radius * ca, radius * sa, z)),
        Vector((ca, sa, 0.0)),
        bolt_r=bolt_r,
        bolt_h=bolt_h,
        mat_bolt=mat_bolt,
        mat_recess=mat_recess,
    )


def _add_micro_barrel_screws(
    bm: Any,
    h: dict[str, Any],
    radius: float,
    z: float,
    count: int = 4,
    *,
    phase_rad: float = 0.0,
    bolt_r: float = 0.0017,
    bolt_h: float = 0.0010,
    matrix: Any = None,
    mat_bolt: int = 1,
    mat_recess: int = 0,
) -> None:
    xf = matrix if matrix is not None else Matrix.Identity(4)
    rot_only = xf.to_3x3()
    for i in range(count):
        ang = phase_rad + (2.0 * math.pi * i) / count
        ca, sa = math.cos(ang), math.sin(ang)
        pos = xf @ Vector((radius * ca, radius * sa, z))
        nrm = (rot_only @ Vector((ca, sa, 0.0))).normalized()
        _add_micro_socket_bolt(
            bm,
            h,
            pos,
            nrm,
            bolt_r=bolt_r,
            bolt_h=bolt_h,
            mat_bolt=mat_bolt,
            mat_recess=mat_recess,
        )


def _add_micro_clevis_at(
    bm: Any,
    h: dict[str, Any],
    center: Any,
    radial_dir: Any,
    *,
    cheek_gap: float,
    cheek_thick: float,
    cheek_depth: float,
    cheek_height: float,
    pin_radius: float,
    bevel: float = 0.0012,
    mat_body: int = 0,
    mat_pin: int = 1,
    mat_collar: int = 2,
) -> None:
    """Add crisp miniature probe-scale forged clevis cheeks + MoS2 hinge pin + retainer washers."""
    r_dir = radial_dir.normalized()
    up = Vector((0.0, 0.0, 1.0))
    tan_dir = up.cross(r_dir).normalized()
    rot_m = Matrix((r_dir, tan_dir, up)).transposed().to_4x4()

    for sign in (-1.0, 1.0):
        y_off = sign * (0.5 * cheek_gap + 0.5 * cheek_thick)
        cheek_center = center - r_dir * (0.32 * cheek_depth) + tan_dir * y_off
        h["box"](
            bm,
            (cheek_depth, cheek_thick, cheek_height),
            (cheek_center.x, cheek_center.y, cheek_center.z),
            rot_mat=rot_m,
            bevel=bevel,
            bevel_segments=2,
            mat_idx=mat_body,
        )

    pin_half = 0.5 * cheek_gap + cheek_thick + 0.0026
    pin_rot = Matrix((up, r_dir, tan_dir)).transposed().to_4x4()
    xf_pin = Matrix.Translation(center) @ pin_rot
    h["chamfer_cyl"](
        bm,
        pin_radius,
        -pin_half,
        +pin_half,
        chamfer=min(0.0008, pin_radius * 0.22),
        segments=20,
        matrix=xf_pin,
        mat_idx=mat_pin,
    )
    for sign in (-1.0, 1.0):
        z_in = sign * (0.5 * cheek_gap + cheek_thick)
        z_out = sign * (0.5 * cheek_gap + cheek_thick + 0.0018)
        h["chamfer_cyl"](
            bm,
            pin_radius * 1.38,
            min(z_in, z_out),
            max(z_in, z_out),
            chamfer=0.0005,
            segments=20,
            matrix=xf_pin,
            mat_idx=mat_collar,
        )


def build_slim_flange(p: ALRParams, mats: dict[str, Any]) -> list[Any]:
    """Build ultra-clean wafer-thin 0.625 m CNC precision rim with underside pockets & micro clevises."""
    h = _require_blender_helpers()
    bm = bmesh.new()
    m_list = [
        mats["Mat_Alum_CNC"],      # 0 (machined 7075 precision rim)
        mats["Mat_Steel_Brushed"], # 1 (dainty micro socket fasteners)
        mats["Mat_Ti_HeatTint"],   # 2 (compact forged lower nozzle-facing clevises)
        mats["Mat_MoS2_Pin"],      # 3 (MoS2 hinge pins)
        mats["Mat_Ti_Dark"],       # 4 (counterbore recesses & pin collars)
    ]

    r_tank = p.radius              # 0.3125 m
    r_out = p.r_b                  # 0.3265 m
    r_in = r_tank - 0.042          # 0.2705 m (delicate 56 mm total ring width)
    z_lo = p.flange_z_min          # -0.010 m
    z_hi = p.flange_z_max          # +0.032 m (42 mm tall)
    z_mid = p.flange_z_center      # +0.011 m

    # Precision-chamfered slim ring profile with clean underside lightening channel
    profile = [
        (r_in, z_hi),
        (r_out - 0.0035, z_hi),
        (r_out, z_hi - 0.0040),
        (r_out, z_lo + 0.0040),
        (r_out - 0.0035, z_lo),
        (r_out - 0.0130, z_lo),
        (r_out - 0.0130, z_lo + 0.0170),
        (r_in + 0.0120, z_lo + 0.0170),
        (r_in + 0.0120, z_lo),
        (r_in, z_lo),
    ]
    h["revolve"](bm, profile, segments=72, closed_loop=True, mat_idx=0)

    # Subtle stepped upper seat lip inside the outer rim for crisp specular highlight line
    h["revolve"](
        bm,
        [
            (r_in + 0.002, z_hi),
            (r_out - 0.008, z_hi),
            (r_out - 0.0095, z_hi + 0.0018),
            (r_in + 0.0035, z_hi + 0.0018),
        ],
        segments=72,
        closed_loop=True,
        mat_idx=0,
    )

    # 16 fine machined radial lightening webs dividing the underside channel cleanly
    num_webs = 16
    r_web_mid = 0.5 * ((r_out - 0.0125) + (r_in + 0.0115))
    web_rad_len = (r_out - 0.0125) - (r_in + 0.0115) + 0.003
    for i in range(num_webs):
        ang = (2.0 * math.pi * i) / num_webs
        ca, sa = math.cos(ang), math.sin(ang)
        h["box"](
            bm,
            (web_rad_len, 0.0068, 0.0165),
            (r_web_mid * ca, r_web_mid * sa, z_lo + 0.0085),
            rot_mat=Matrix.Rotation(ang, 4, "Z"),
            bevel=0.0009,
            mat_idx=0,
        )

    # 16 dainty recessed micro socket-head bolts on top face & outer rim
    # Avoid colliding with lower B1/B2 clevises by skipping radial bolts within 5.5 deg of any B anchor
    b_angles_deg = [
        (az + sign * p.brace_az_deg) % 360.0
        for az in p.leg_azimuths_deg
        for sign in (-1.0, 1.0)
    ]

    def _near_b(deg: float) -> bool:
        for ba in b_angles_deg:
            diff = abs((deg - ba + 180.0) % 360.0 - 180.0)
            if diff < 6.0:
                return True
        return False

    def _near_leg(deg: float) -> bool:
        for la in p.leg_azimuths_deg:
            diff = abs((deg - la + 180.0) % 360.0 - 180.0)
            if diff < 7.5:
                return True
        return False

    for i in range(16):
        deg = (360.0 * i) / 16.0 + 11.25
        ang = math.radians(deg)
        ca, sa = math.cos(ang), math.sin(ang)
        if not _near_leg(deg):
            _add_micro_socket_bolt(
                bm,
                h,
                ((r_out - 0.0085) * ca, (r_out - 0.0085) * sa, z_hi + 0.0018),
                (0.0, 0.0, 1.0),
                bolt_r=0.0028,
                bolt_h=0.0017,
                mat_bolt=1,
                mat_recess=4,
            )
        if not _near_b(deg):
            _add_micro_radial_bolt(
                bm,
                h,
                r_out - 0.0004,
                ang,
                z_mid,
                bolt_r=0.0027,
                bolt_h=0.0016,
                mat_bolt=1,
                mat_recess=4,
            )

    # Compact forged lower Heim-joint clevis lugs seated cleanly at exact B1/B2
    for az_deg in p.leg_azimuths_deg:
        for sign in (-1.0, 1.0):
            b_az = math.radians(az_deg + sign * p.brace_az_deg)
            b_pt = Vector((p.r_b * math.cos(b_az), p.r_b * math.sin(b_az), p.z_brace))
            r_dir = Vector((math.cos(b_az), math.sin(b_az), 0.0))
            _add_micro_clevis_at(
                bm,
                h,
                b_pt,
                r_dir,
                cheek_gap=0.0125,
                cheek_thick=0.0050,
                cheek_depth=0.0220,
                cheek_height=0.0220,
                pin_radius=0.0040,
                bevel=0.0011,
                mat_body=2,
                mat_pin=3,
                mat_collar=4,
            )

    return [finalize_mesh("ALR06_SlimFlange", bm, m_list)]


def build_compact_pads(p: ALRParams, mats: dict[str, Any]) -> list[Any]:
    """Build delicate flush curved CNC mounting pads on R=0.3125 m tank wall (0.0 mm gap)."""
    h = _require_blender_helpers()
    bm = bmesh.new()
    m_list = [
        mats["Mat_Alum_CNC"],      # 0 (flush curved CNC tank mounting pads)
        mats["Mat_Steel_Brushed"], # 1 (micro hex socket bolts)
        mats["Mat_Ti_HeatTint"],   # 2 (low-profile backing gusset & clevis ears)
        mats["Mat_MoS2_Pin"],      # 3 (hinge pins)
        mats["Mat_Ti_Dark"],       # 4 (counterbore recesses)
    ]

    for az_deg in p.leg_azimuths_deg:
        for sign in (-1.0, 1.0):
            b_az = math.radians(az_deg + sign * p.brace_az_deg)
            ca, sa = math.cos(b_az), math.sin(b_az)
            r_dir = Vector((ca, sa, 0.0))
            rot_z = Matrix.Rotation(b_az, 4, "Z")

            # Delicate curved CNC base pad hugging R=0.3125 m tank skirt (zero below-seam hang)
            h["curved_plate"](
                bm,
                p.radius - 0.014,
                p.radius + 0.0052,
                +0.003,
                +0.044,
                b_az,
                math.radians(4.4),
                arc_segments=10,
                bevel_edge=0.0009,
                mat_idx=0,
            )
            # Subtle stepped central boss
            h["curved_plate"](
                bm,
                p.radius + 0.0042,
                p.radius + 0.0068,
                +0.006,
                +0.040,
                b_az,
                math.radians(2.4),
                arc_segments=8,
                bevel_edge=0.0007,
                mat_idx=0,
            )

            # 4 miniature recessed hex socket bolts anchored through the pad corners
            for d_az in (-3.2, +3.2):
                for bz in (+0.011, +0.036):
                    _add_micro_radial_bolt(
                        bm,
                        h,
                        p.radius + 0.0050,
                        b_az + math.radians(d_az),
                        bz,
                        bolt_r=0.0024,
                        bolt_h=0.0014,
                        mat_bolt=1,
                        mat_recess=4,
                    )

            # Flush backing gusset strictly within pad bounds
            spine_xz = [
                (p.radius - 0.008, +0.005),
                (p.radius + 0.0068, +0.005),
                (p.radius + 0.0068, +0.037),
                (p.radius - 0.008, +0.039),
            ]
            h["extrude_xz"](
                bm,
                spine_xz,
                -0.0095,
                +0.0095,
                matrix=rot_z,
                bevel=0.0010,
                bevel_segments=2,
                mat_idx=2,
            )

            # Low-profile forged lower clevis ears at exact B1/B2
            b_pt = Vector((p.r_b * ca, p.r_b * sa, p.z_brace))
            _add_micro_clevis_at(
                bm,
                h,
                b_pt,
                r_dir,
                cheek_gap=0.0125,
                cheek_thick=0.0050,
                cheek_depth=0.0200,
                cheek_height=0.0210,
                pin_radius=0.0040,
                bevel=0.0010,
                mat_body=2,
                mat_pin=3,
                mat_collar=4,
            )

        # Flush curved lower continuation pad directly under each upper wrap-lug
        u_az = math.radians(az_deg)
        h["curved_plate"](
            bm,
            p.radius - 0.014,
            p.radius + 0.0082,
            +0.003,
            +0.056,
            u_az,
            math.radians(6.2),
            arc_segments=10,
            bevel_edge=0.0009,
            mat_idx=0,
        )
        for d_az in (-4.1, +4.1):
            _add_micro_radial_bolt(
                bm,
                h,
                p.radius + 0.0080,
                u_az + math.radians(d_az),
                +0.017,
                bolt_r=0.0026,
                bolt_h=0.0015,
                mat_bolt=1,
                mat_recess=4,
            )

    return [finalize_mesh("ALR06_CompactRimless", bm, m_list)]


def build_upper_wrap_lugs(p: ALRParams, mats: dict[str, Any]) -> list[Any]:
    """Build sleek miniature forged upper wrap-lugs hugging the 0.625 m probe bus cleanly."""
    h = _require_blender_helpers()
    bm = bmesh.new()
    m_list = [
        mats["Mat_Alum_CNC"],      # 0 (contoured wrap-saddle & actuator end cap)
        mats["Mat_Steel_Brushed"], # 1 (micro fasteners)
        mats["Mat_Ti_Dark"],       # 2 (forged hinge cheeks & actuator drum)
        mats["Mat_MoS2_Pin"],      # 3 (stainless/MoS2 hinge pin)
    ]

    for az_deg in p.leg_azimuths_deg:
        az = math.radians(az_deg)
        ca, sa = math.cos(az), math.sin(az)
        r_dir = Vector((ca, sa, 0.0))
        tan_dir = Vector((-sa, ca, 0.0))
        up = Vector((0.0, 0.0, 1.0))

        # Sleek contoured curved wrap-saddle hugging R=0.3125 m probe bus (0.0 mm gap)
        h["curved_plate"](
            bm,
            p.radius - 0.005,
            p.radius + 0.0092,
            +0.026,
            p.wrap_lug_h + 0.036,
            az,
            math.radians(6.4),
            arc_segments=12,
            bevel_edge=0.0010,
            mat_idx=0,
        )

        # 4 clean micro socket-head bolts on saddle flanks
        for d_az in (-4.4, +4.4):
            for bz in (0.052, p.wrap_lug_h + 0.020):
                _add_micro_radial_bolt(
                    bm,
                    h,
                    p.radius + 0.0090,
                    az + math.radians(d_az),
                    bz,
                    bolt_r=0.0026,
                    bolt_h=0.0016,
                    mat_bolt=1,
                    mat_recess=2,
                )

        # Miniature forged twin hinge cheeks projecting out to Anchor A (R_a, wrap_lug_h)
        a_pt = Vector((p.r_a * ca, p.r_a * sa, p.wrap_lug_h))
        _add_micro_clevis_at(
            bm,
            h,
            a_pt,
            r_dir,
            cheek_gap=0.0230,
            cheek_thick=0.0072,
            cheek_depth=0.0340,
            cheek_height=0.0350,
            pin_radius=0.0058,
            bevel=0.0012,
            mat_body=2,
            mat_pin=3,
            mat_collar=0,
        )

        # Compact micro-actuator drum (+tan cheek)
        act_rot = Matrix((up, r_dir, tan_dir)).transposed().to_4x4()
        drum_pos = a_pt + tan_dir * 0.0215
        xf_drum = Matrix.Translation(drum_pos) @ act_rot
        h["chamfer_cyl"](bm, 0.0142, 0.0, 0.0175, chamfer=0.0015, segments=28, matrix=xf_drum, mat_idx=2)
        h["chamfer_cyl"](bm, 0.0115, 0.0168, 0.0220, chamfer=0.0011, segments=28, matrix=xf_drum, mat_idx=0)
        # 3 dainty micro cap screws on actuator end-plate
        for k in range(3):
            a_cap = math.radians(30.0 + 120.0 * k)
            local_b = Vector((0.0076 * math.cos(a_cap), 0.0076 * math.sin(a_cap), 0.0220))
            _add_micro_socket_bolt(
                bm,
                h,
                xf_drum @ local_b,
                tan_dir,
                bolt_r=0.0016,
                bolt_h=0.0010,
                mat_bolt=1,
                mat_recess=2,
            )

        # Slim opposite-side bearing retainer cap (-tan cheek)
        cap_pos = a_pt - tan_dir * 0.0215
        h["chamfer_cyl"](
            bm,
            0.0108,
            -0.0062,
            0.0,
            chamfer=0.0011,
            segments=24,
            matrix=Matrix.Translation(cap_pos) @ act_rot,
            mat_idx=2,
        )

    return [finalize_mesh("ALR06_UpperWrapLugs", bm, m_list)]


def _build_upper_tube(p: ALRParams, leg_idx: int, mats: dict[str, Any]) -> Any:
    """Bare slender dark hard-anodized titanium upper tube + forged hinge knuckle (ZERO Kapton)."""
    h = _require_blender_helpers()
    bm = bmesh.new()
    m_list = [
        mats["Mat_Ti_Dark"],       # 0 (slender dark hard-anodized Ti barrel)
        mats["Mat_Alum_CNC"],      # 1 (forged clevis head & clamp collar)
        mats["Mat_Steel_Brushed"], # 2 (micro screws & stepped end guide bushing)
        mats["Mat_MoS2_Pin"],      # 3 (MoS2 hinge pin bore)
    ]
    e = p.clevis_axis_offset

    # Precision machined clevis knuckle at Anchor A (0, 0, 0)
    pin_rot = Matrix.Rotation(math.radians(90.0), 4, "X")
    h["chamfer_cyl"](bm, 0.0105, -0.0110, +0.0110, chamfer=0.0014, segments=28, matrix=pin_rot, mat_idx=1)
    h["chamfer_cyl"](bm, 0.0072, -0.0116, +0.0116, chamfer=0.0008, segments=24, matrix=pin_rot, mat_idx=3)

    # Slim sculpted gooseneck linking (0,0,0) -> (e, 0, upper_tube_start)
    neck_mid = (0.5 * e, 0.0, 0.5 * p.upper_tube_start + 0.004)
    neck_tilt = math.atan2(e, p.upper_tube_start)
    h["box"](
        bm,
        (0.0185, 0.0195, p.upper_tube_start + 0.015),
        neck_mid,
        rot_mat=Matrix.Rotation(neck_tilt, 4, "Y"),
        bevel=0.0018,
        bevel_segments=2,
        mat_idx=1,
    )

    # Bare slender dark-anodized titanium outer tube (r = 0.0138 m)
    m_axis = Matrix.Translation(Vector((e, 0.0, 0.0)))
    h["chamfer_cyl"](
        bm,
        0.0138,
        p.upper_tube_start,
        p.upper_tube_end,
        chamfer=0.0014,
        segments=36,
        mat_idx=0,
        matrix=m_axis,
    )
    # Compact upper CNC clamp collar + 4 micro radial socket screws (stops at 0.040, 5mm clear stowed)
    h["chamfer_cyl"](
        bm,
        0.0160,
        p.upper_tube_start,
        p.upper_tube_start + 0.016,
        chamfer=0.0015,
        segments=36,
        mat_idx=1,
        matrix=m_axis,
    )
    _add_micro_barrel_screws(
        bm,
        h,
        0.0158,
        p.upper_tube_start + 0.008,
        count=4,
        phase_rad=math.radians(45.0),
        bolt_r=0.0016,
        bolt_h=0.0010,
        matrix=m_axis,
        mat_bolt=2,
        mat_recess=0,
    )
    # Subtle stepped brushed-stainless end guide bushing at end of upper tube
    h["chamfer_cyl"](
        bm,
        0.0144,
        p.upper_tube_end - 0.014,
        p.upper_tube_end,
        chamfer=0.0012,
        segments=36,
        mat_idx=2,
        matrix=m_axis,
    )

    return finalize_mesh(f"ALR06_Leg{leg_idx}_UpperTube", bm, m_list)


def _build_mid_sleeve(p: ALRParams, leg_idx: int, mats: dict[str, Any]) -> Any:
    """Minimal precision CNC slip-collar at Collar C + sleek close-fitting tube (ZERO bellows/Kapton)."""
    h = _require_blender_helpers()
    bm = bmesh.new()
    m_list = [
        mats["Mat_Ti_Dark"],       # 0 (close-fitting slender Ti mid tube & wiper ring)
        mats["Mat_Steel_Brushed"], # 1 (stainless exit gland & micro screws)
        mats["Mat_Alum_CNC"],      # 2 (precision machined Collar C slip-ring)
        mats["Mat_MoS2_Pin"],      # 3 (dainty Heim ear pins)
    ]

    # Ultra-sleek close-fitting telescoping mid tube (only 1.6 mm outside upper tube — bare-strut look)
    h["chamfer_cyl"](
        bm,
        0.0154,
        -p.mid_sleeve_up,
        +0.012,
        chamfer=0.0013,
        segments=36,
        mat_idx=0,
    )
    # Minimal CNC upper dust-wiper lip ring at top edge of sliding tube
    h["chamfer_cyl"](
        bm,
        0.0168,
        -p.mid_sleeve_up,
        -p.mid_sleeve_up + 0.011,
        chamfer=0.0013,
        segments=36,
        mat_idx=2,
    )

    # Crisp minimal precision CNC slip-collar ring at Collar C (z = 0)
    h["chamfer_cyl"](bm, 0.0188, -0.014, +0.014, chamfer=0.0020, segments=32, mat_idx=2)
    _add_micro_barrel_screws(
        bm,
        h,
        0.0186,
        0.0,
        count=4,
        phase_rad=math.radians(45.0),
        bolt_r=0.0017,
        bolt_h=0.0010,
        mat_bolt=1,
        mat_recess=0,
    )

    # Fine dark-Ti dust wiper ring + brushed-stainless piston exit gland below Collar C
    h["chamfer_cyl"](bm, 0.0162, +0.014, +0.025, chamfer=0.0014, segments=32, mat_idx=0)
    h["chamfer_cyl"](bm, 0.0132, +0.024, +p.mid_sleeve_down, chamfer=0.0013, segments=32, mat_idx=1)
    h["chamfer_cyl"](
        bm,
        0.0114,
        +p.mid_sleeve_down - 0.001,
        +p.mid_sleeve_down + 0.005,
        chamfer=0.0010,
        segments=32,
        mat_idx=0,
    )

    # Delicate lateral Heim clevis ears at (x = +collar_ear_n, y = +/-collar_ear_y, z = 0)
    for sign in (-1.0, 1.0):
        # Slim CNC stand-off neck from Collar C to Heim ears
        h["box"](
            bm,
            (0.0135, 0.0115, 0.0165),
            (0.5 * p.collar_ear_n + 0.002, sign * (p.collar_ear_y - 0.0055), 0.0),
            bevel=0.0013,
            bevel_segments=2,
            mat_idx=2,
        )
        # Twin miniature dark-Ti clevis cheeks straddling the Heim rod-end
        for dz in (-0.0062, +0.0062):
            h["box"](
                bm,
                (0.0125, 0.0120, 0.0038),
                (p.collar_ear_n, sign * p.collar_ear_y, dz),
                bevel=0.0009,
                bevel_segments=2,
                mat_idx=0,
            )
        # Dainty MoS2 vertical Heim pin
        h["chamfer_cyl"](
            bm,
            0.0033,
            -0.0098,
            +0.0098,
            chamfer=0.0007,
            segments=18,
            matrix=Matrix.Translation(Vector((p.collar_ear_n, sign * p.collar_ear_y, 0.0))),
            mat_idx=3,
        )

    return finalize_mesh(f"ALR06_Leg{leg_idx}_MidSleeve", bm, m_list)


def _build_inner_piston(p: ALRParams, leg_idx: int, mats: dict[str, Any]) -> Any:
    """Slender mirror-chrome inner piston rod + miniature stainless ankle fork & spherical ball-joint."""
    h = _require_blender_helpers()
    bm = bmesh.new()
    m_list = [
        mats["Mat_Chrome_Piston"], # 0 (slender mirror-chrome piston rod)
        mats["Mat_Steel_Brushed"], # 1 (crisp miniature stainless ankle fork)
        mats["Mat_Ti_Mid"],        # 2 (captive spherical titanium ball-joint)
        mats["Mat_MoS2_Pin"],      # 3 (transverse MoS2 ankle pin)
        mats["Mat_Ti_Dark"],       # 4 (micro stop collar & pin retainer caps)
    ]

    # Slender polished mirror-chrome piston rod (r = 0.0095 m) running upward [-inner_rod_length, -0.024]
    h["chamfer_cyl"](
        bm,
        0.0095,
        -p.inner_rod_length,
        -0.024,
        chamfer=0.0010,
        segments=32,
        mat_idx=0,
    )
    # Minimal dark-Ti lower stop collar
    h["chamfer_cyl"](bm, 0.0124, -0.035, -0.023, chamfer=0.0013, segments=28, mat_idx=4)

    # Crisp miniature brushed-stainless ankle fork yoke gripping the ball-joint at (0, 0, 0)
    h["chamfer_cyl"](bm, 0.0128, -0.024, -0.015, chamfer=0.0013, segments=28, mat_idx=1)
    for sign in (-1.0, 1.0):
        h["box"](
            bm,
            (0.0155, 0.0048, 0.0235),
            (0.0, sign * 0.0140, -0.0055),
            bevel=0.0011,
            bevel_segments=2,
            mat_idx=1,
        )

    # Miniature transverse MoS2 ankle pin + dark-Ti end caps
    pin_rot = Matrix.Rotation(math.radians(90.0), 4, "X")
    h["chamfer_cyl"](bm, 0.0040, -0.0185, +0.0185, chamfer=0.0008, segments=18, matrix=pin_rot, mat_idx=3)
    for sign in (-1.0, 1.0):
        z0 = sign * 0.0164
        z1 = sign * 0.0180
        h["chamfer_cyl"](
            bm,
            0.0056,
            min(z0, z1),
            max(z0, z1),
            chamfer=0.0005,
            segments=18,
            matrix=pin_rot,
            mat_idx=4,
        )

    # Captive spherical titanium ankle ball-joint centered at exact Tip (0, 0, 0)
    h["sphere"](bm, 0.0125, (0.0, 0.0, 0.0), u_segments=28, v_segments=18, mat_idx=2)

    return finalize_mesh(f"ALR06_Leg{leg_idx}_InnerPiston", bm, m_list)


def _build_brace_outer(p: ALRParams, leg_idx: int, side_idx: int, mats: dict[str, Any]) -> Any:
    """Fine slender V-brace outer pushrod tube (r=0.0065 m) with dainty titanium Heim rod-end."""
    h = _require_blender_helpers()
    bm = bmesh.new()
    m_list = [
        mats["Mat_Ti_Dark"],       # 0 (slender dark Ti outer pushrod sleeve)
        mats["Mat_Steel_Brushed"], # 1 (shank & wiper lip)
        mats["Mat_Ti_HeatTint"],   # 2 (lower Heim rod-end near micro nozzle)
        mats["Mat_Alum_CNC"],      # 3 (hex jam nut & mouth wiper collar)
    ]

    c_end = p.brace_clevis_end
    l_out = p.brace_outer_len

    # Dainty spherical titanium Heim rod-end eye at (0, 0, 0)
    h["sphere"](bm, 0.0056, (0.0, 0.0, 0.0), u_segments=18, v_segments=12, mat_idx=2)
    h["chamfer_cyl"](bm, 0.0044, 0.0038, c_end + 0.003, chamfer=0.0007, segments=18, mat_idx=1)
    # Miniature 6-sided CNC hex jam nut
    h["chamfer_cyl"](bm, 0.0074, c_end, c_end + 0.0075, chamfer=0.0008, segments=6, mat_idx=3)
    # Fine slender telescoping outer pushrod tube (r = 0.0065 m)
    h["chamfer_cyl"](bm, 0.0065, c_end + 0.0065, c_end + l_out, chamfer=0.0009, segments=24, mat_idx=0)
    # Crisp CNC mouth wiper collar + stainless exit lip
    h["chamfer_cyl"](
        bm,
        0.0078,
        c_end + l_out - 0.010,
        c_end + l_out + 0.002,
        chamfer=0.0009,
        segments=24,
        mat_idx=3,
    )
    h["chamfer_cyl"](
        bm,
        0.0058,
        c_end + l_out + 0.0015,
        c_end + l_out + 0.0055,
        chamfer=0.0007,
        segments=20,
        mat_idx=1,
    )

    return finalize_mesh(f"ALR06_Leg{leg_idx}_Brace{side_idx}_Outer", bm, m_list)


def _build_brace_inner(p: ALRParams, leg_idx: int, side_idx: int, mats: dict[str, Any]) -> Any:
    """Fine slender V-brace inner mirror-chrome pushrod (r=0.0042 m) with dainty Heim rod-end."""
    h = _require_blender_helpers()
    bm = bmesh.new()
    m_list = [
        mats["Mat_Chrome_Piston"], # 0 (slender mirror-chrome inner pushrod)
        mats["Mat_Steel_Brushed"], # 1 (dainty spherical Heim rod-end)
        mats["Mat_Alum_CNC"],      # 2 (miniature collar shank)
    ]

    c_end = p.brace_clevis_end
    l_in = p.brace_inner_len

    h["sphere"](bm, 0.0052, (0.0, 0.0, 0.0), u_segments=18, v_segments=12, mat_idx=1)
    h["chamfer_cyl"](bm, 0.0050, 0.0038, c_end + 0.0045, chamfer=0.0007, segments=18, mat_idx=2)
    h["chamfer_cyl"](bm, 0.0042, c_end + 0.0030, c_end + l_in, chamfer=0.0007, segments=20, mat_idx=0)

    return finalize_mesh(f"ALR06_Leg{leg_idx}_Brace{side_idx}_Inner", bm, m_list)


def build_leg_parts(
    p: ALRParams,
    leg_idx: int,
    state: LegKinematics,
    mats: dict[str, Any],
) -> dict[str, Any]:
    """Build all local-space animated parts for one ALR-06 probe leg."""
    del state  # Local-space parts are posed analytically by pose_tier_rig()
    return {
        "upper_tube": _build_upper_tube(p, leg_idx, mats),
        "mid_sleeve": _build_mid_sleeve(p, leg_idx, mats),
        "inner_piston": _build_inner_piston(p, leg_idx, mats),
        "brace1_outer": _build_brace_outer(p, leg_idx, 1, mats),
        "brace1_inner": _build_brace_inner(p, leg_idx, 1, mats),
        "brace2_outer": _build_brace_outer(p, leg_idx, 2, mats),
        "brace2_inner": _build_brace_inner(p, leg_idx, 2, mats),
    }


def build_hooks() -> TierGeometryHooks:
    """Return canonical TierGeometryHooks for ALR-06 'Surveyor'."""
    return TierGeometryHooks(
        build_slim_flange=build_slim_flange,
        build_compact_pads=build_compact_pads,
        build_upper_wrap_lugs=build_upper_wrap_lugs,
        build_leg_parts=build_leg_parts,
        leg_parts_in_local_space=True,
    )


# ---------------------------------------------------------------------------
# CLI Entrypoint (Offline --test or Headless Blender Cycles Macro Suite)
# ---------------------------------------------------------------------------


def _parse_args(argv: list[str]) -> argparse.Namespace:
    # Strip Blender's own CLI flags when invoked via `blender --background --python ...`
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    elif HAS_BLENDER:
        argv = []
    parser = argparse.ArgumentParser(description="ALR-06 'Surveyor' tier verification & Cycles render")
    parser.add_argument(
        "--test",
        action="store_true",
        help="Run offline pure-Python kinematics & clearance verification (no Blender required).",
    )
    parser.add_argument(
        "--samples",
        type=int,
        default=64,
        help="Cycles render samples per panel (default: 64).",
    )
    parser.add_argument(
        "--threads",
        type=int,
        default=4,
        help="Cycles CPU render threads (default: 4).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)

    report = verify()
    s = report["summary"]
    print(
        f"[ALR-06 'Surveyor'] Kinematics PASS (3/4/6 legs x 101 frames + 0.70x..1.35x stroke)\n"
        f"  Stowed:   OD={s['stowed_outer_diameter_m']:.3f} m, topZ={s['stowed_top_z_m']:.3f} m "
        f"(tank={ALR06_PARAMS.ref_tank_h:.2f} m), wall_clear=+{s['min_wall_clearance_m']*1000:.1f} mm\n"
        f"  Spans:    Steep={s['steep_span_m']:.3f} m | Nominal={s['nominal_span_m']:.3f} m | "
        f"Wide={s['wide_span_m']:.3f} m\n"
        f"  Belly:    Steep={s['steep_belly_clearance_m']:.3f} m | "
        f"Nominal={s['nominal_belly_clearance_m']:.3f} m | "
        f"Wide={s['wide_belly_clearance_m']:.3f} m (nozzle +{s['wide_nozzle_clearance_m']*1000:.1f} mm)\n"
        f"  Margins:  clevis_gap={s['min_adjacent_clevis_gap_m']*1000:.1f} mm | "
        f"min_overlap={s['min_overall_rod_engagement_m']*1000:.1f} mm | "
        f"1.35x_overlap={s['min_ext_135_rod_overlap_m']*1000:.1f} mm"
    )

    if args.test:
        print(json.dumps(report["summary"], indent=2))
        return 0

    if not HAS_BLENDER:
        raise RuntimeError(
            "Invoke with `--test` for offline kinematics verification, or run inside Blender 4.2 LTS "
            "to render the 2x2 Cycles macro suite."
        )

    out_dir = _REPO_ROOT / "mods/OOPS_Parts/blender/out/tier_alr06"
    sheet_path = _REPO_ROOT / "mods/OOPS_Parts/renders/blender_p4_alr06_macro.png"
    render_tier_macro_suite(
        ALR06_SPEC,
        build_hooks(),
        out_dir=out_dir,
        final_sheet_path=sheet_path,
        samples=args.samples,
        threads=args.threads,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
