#!/usr/bin/env python3
"""Build and verify B.A.S. Mod 2B (Centrifuge & Helios 2 Docking Terminal) blueprint."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from docs.blueprints.bas.bas_math import (
    compose_pose,
    get_node_y,
    make_part_entry,
    three_quat_to_unity_euler,
    verify_module_unlocked_and_meshes,
)
from tools.mu_parser import (
    PartConfigIndex,
    build_part_mesh,
    mat4_from_trs,
    quat_from_axis_angle,
    quat_mul,
    quat_normalize,
    quat_rotate_vec,
    unity_euler_to_three_quat,
)

BAS_DIR = Path(__file__).resolve().parent
OUT_JSON = BAS_DIR / "mod_2b_centrifuge_berth.json"
SYMLINK_JSON = BAS_DIR.parent / "bas_mod_2b_centrifuge_berth.json"


def _world_mesh_extents(
    idx: PartConfigIndex, part_name: str, pos: list[float], rot_deg: list[float]
) -> tuple[float, float, float, float]:
    """Return (r_min, r_max, y_min, y_max) of all mesh vertices in local module space."""
    m = build_part_mesh(part_name, idx)
    q = tuple(unity_euler_to_three_quat(*rot_deg))
    r_min = float("inf")
    r_max = 0.0
    y_min = float("inf")
    y_max = float("-inf")
    for sm in m["submeshes"]:
        pts = sm.get("positions") or []
        bt = sm.get("base_transform")
        mat = (
            mat4_from_trs(
                (bt[0], bt[1], bt[2]),
                (bt[3], bt[4], bt[5], bt[6]),
                (bt[7], bt[8], bt[9]),
            )
            if bt
            else None
        )
        for k in range(0, len(pts), 3):
            vx, vy, vz = pts[k], pts[k + 1], pts[k + 2]
            if mat:
                x = mat[0][0] * vx + mat[0][1] * vy + mat[0][2] * vz + mat[0][3]
                y = mat[1][0] * vx + mat[1][1] * vy + mat[1][2] * vz + mat[1][3]
                z = mat[2][0] * vx + mat[2][1] * vy + mat[2][2] * vz + mat[2][3]
            else:
                x, y, z = vx, vy, vz
            rx, ry, rz = quat_rotate_vec(q, (x, y, z))
            wx, wy, wz = pos[0] + rx, pos[1] + ry, pos[2] + rz
            r = math.hypot(wx, wz)
            r_min = min(r_min, r)
            r_max = max(r_max, r)
            y_min = min(y_min, wy)
            y_max = max(y_max, wy)
    return r_min, r_max, y_min, y_max


def build_mod_2b() -> dict[str, Any]:
    idx = PartConfigIndex.load()
    parts: list[dict[str, Any]] = []

    def stack_up(
        part_name: str,
        cursor_y: float,
        *,
        inverted: bool = False,
    ) -> tuple[float, float]:
        """Compute exact (origin_y, next_top_y) snapping bottom (or top if inverted) onto cursor_y."""
        sp = idx.resolve(part_name)
        assert sp is not None, f"Missing part {part_name}"
        top_y = get_node_y(sp, "top")
        bot_y = get_node_y(sp, "bottom")
        if inverted:
            # Under rot=[0,0,180], local +Y maps to -Y: top node sits at origin_y - top_y = cursor_y
            origin_y = cursor_y + top_y
            next_y = origin_y - bot_y
        else:
            origin_y = cursor_y - bot_y
            next_y = origin_y + top_y
        return round(origin_y, 5), round(next_y, 5)

    # ------------------------------------------------------------------
    # 1. Core Upright VAB Stack (Bottom IF-HAB-FORE @ Y=0.0000 -> Top Helios 2 Berth @ Y=21.3060)
    # ------------------------------------------------------------------
    y = 0.0

    # 1. Inverted Clamp-O-Tron 'Grande' (3.75 m mating port for IF-HAB-FORE)
    y_grande, y = stack_up("restock-docking-375-1", y, inverted=True)
    assert abs(y_grande - 0.253) < 1e-4 and abs(y - 0.380) < 1e-4, (y_grande, y)
    parts.append(
        make_part_entry(
            idx,
            pid="m2b_aft_dock_grande",
            callout=1,
            part_name="restock-docking-375-1",
            pos3d=[0.0, y_grande, 0.0],
            rot3d_deg=[0.0, 0.0, 180.0],
            symmetry="1× (Bottom Axial Mate — IF-HAB-FORE)",
            fuel_config="3.75 m 'Grande' (size3) Mating Port • Ring Face at Local Y=0.000 m (-Y)",
            paw_tweaks=[
                "Mount inverted at bottom of PXL-E 'Mercury' (node_stack_top facing -Y at Y=0.000 m)",
                "Enable Fuel Crossfeed = ON after docking to Mod 2A (IF-HAB-FORE); Autostrut -> Grandparent",
            ],
            why="Structural 3.75 m Clamp-O-Tron 'Grande' (size3) rigid mating collar locking Mod 2B onto Mod 2A's forward port (IF-HAB-FORE).",
            fill_color="#94a3b8",
            stroke_color="#475569",
        )
    )

    # 2. PXL-E 'Mercury' Extensible Centrifuge (14 deployed crew, 24.28 m ring, SoilRecycler 14)
    y_cent, y = stack_up("sspx-expandable-centrifuge-375-1", y)
    assert abs(y_cent - 7.050) < 1e-4 and abs(y - 11.064) < 1e-4, (y_cent, y)
    parts.append(
        make_part_entry(
            idx,
            pid="m2b_centrifuge_mercury",
            callout=2,
            part_name="sspx-expandable-centrifuge-375-1",
            pos3d=[0.0, y_cent, 0.0],
            rot3d_deg=[0.0, 0.0, 0.0],
            symmetry="1× (3.75 m Core Spine — 24.28 m Deployed Symmetric Ring)",
            resources={"Soil": 700.0},
            fuel_mass_t=0.0,
            fuel_config="14 Deployed Crew • 24.28 m Symmetric Counter-Rotating Ring • SoilRecycler (14 Crew, 3.0 EC/s, 700 Soil Buffer Empty at Launch)",
            paw_tweaks=[
                "Launch STOWED (4.0 m envelope) inside Kronos 1 5.0 m fairing; inflate & spin up ONLY after docking to IF-HAB-FORE",
                "Keep Soil buffer 0/700 at launch (0.000 t wet penalty); activate SoilRecycler once crewed",
                "Enable Autostrut -> Root on PXL-E core hub; verify counter-torque stability via station reaction wheels",
            ],
            why="Primary artificial-gravity long-duration habitat expanding B.A.S. quarters by 14 crew with zero residual torque and built-in 14-crew SoilRecycler.",
            fill_color="#e2e8f0",
            stroke_color="#334155",
        )
    )

    # 3. PXL-2A Conical Adapter (3.75 m -> 2.5 m)
    y_adp375, y = stack_up("sspx-adapter-25-375-1", y)
    assert abs(y_adp375 - 11.200) < 1e-4 and abs(y - 12.013) < 1e-4, (y_adp375, y)
    parts.append(
        make_part_entry(
            idx,
            pid="m2b_adapter_375_25",
            callout=3,
            part_name="sspx-adapter-25-375-1",
            pos3d=[0.0, y_adp375, 0.0],
            rot3d_deg=[0.0, 0.0, 0.0],
            symmetry="1× (3.75 m -> 2.5 m Pressurized Transition)",
            fuel_config="Pressurized 3.75 m to 2.5 m Conical Crew Passage",
            paw_tweaks=[
                "Variant: White (matches PXL-E forward hub); Autostrut -> Grandparent",
            ],
            why="Clean aerodynamic and pressurized structural taper stepping from the 3.75 m PXL-E hub down to the 2.5 m observation lounge and Helios 2 boom.",
            fill_color="#cbd5e1",
            stroke_color="#475569",
        )
    )

    # 4. PPD-24 'Panorama' Observation Lounge (4 crew)
    y_obs, y = stack_up("sspx-observation-25-1", y)
    assert abs(y_obs - 13.387) < 1e-4 and abs(y - 14.761) < 1e-4, (y_obs, y)
    parts.append(
        make_part_entry(
            idx,
            pid="m2b_obs_panorama",
            callout=4,
            part_name="sspx-observation-25-1",
            pos3d=[0.0, y_obs, 0.0],
            rot3d_deg=[0.0, 0.0, 0.0],
            symmetry="1× (2.5 m Observation Lounge — 4 Crew Seats)",
            fuel_config="4 Crew Observation Deck • 360° Panoramic Glazing Overlooking Helios 2 Approach Corridor",
            paw_tweaks=[
                "Launch UNCREWED (0/4 seats occupied) on Kronos 1; drain default Snacks if launch mass budget is tight",
                "Variant: Insulated; Autostrut -> Grandparent",
            ],
            why="4-seat panoramic viewing lounge positioned directly aft of the Helios 2 docking corridor so station crew can visually monitor shuttle approaches.",
            fill_color="#bae6fd",
            stroke_color="#0369a1",
        )
    )

    # 5. PPD-A1 Pressurized Crew Tube (2.5 m Docking Corridor)
    y_tube, y = stack_up("sspx-tube-25-1", y)
    assert abs(y_tube - 16.705) < 1e-4 and abs(y - 18.649) < 1e-4, (y_tube, y)
    parts.append(
        make_part_entry(
            idx,
            pid="m2b_corridor_ppda1",
            callout=5,
            part_name="sspx-tube-25-1",
            pos3d=[0.0, y_tube, 0.0],
            rot3d_deg=[0.0, 0.0, 0.0],
            symmetry="1× (3.89 m Pressurized Docking Boom)",
            fuel_config="Pressurized 2.5 m Crew Tunnel • Extends Helios 2 Berth Clear of Centrifuge & Panorama Glazing",
            paw_tweaks=[
                "Variant: Insulated; keep radial attachments <= 1.60 m so Helios 2 Vulture nose enjoys full 360° roll clearance",
                "Autostrut -> Grandparent",
            ],
            why="3.89 m pressurized docking standoff corridor projecting the Helios 2 berth well ahead of the PXL-E ring and PPD-24 observation windows.",
            fill_color="#e2e8f0",
            stroke_color="#475569",
        )
    )

    # 6. FL-R750 RCS Fuel Tank (750 MP = 3.000 t)
    y_rcs_tank, y = stack_up("RCSTank1-2", y)
    assert abs(y_rcs_tank - 19.149) < 1e-4 and abs(y - 19.649) < 1e-4, (y_rcs_tank, y)
    parts.append(
        make_part_entry(
            idx,
            pid="m2b_rcs_tank_flr750",
            callout=6,
            part_name="RCSTank1-2",
            pos3d=[0.0, y_rcs_tank, 0.0],
            rot3d_deg=[0.0, 0.0, 0.0],
            symmetry="1× (2.5 m Integrated Tug & Station MP Tank)",
            fuel_mass_t=3.0,
            resources={"MonoPropellant": 750.0},
            fuel_config="750 u MonoPropellant (3.000 t) • Integrated Self-Docking Tug Fuel + Post-Dock Helios 2 Refill Reserve",
            paw_tweaks=[
                "Launch 100% FULL (750/750 MP) to power autonomous rendezvous/docking to IF-HAB-FORE and replenish visiting Helios 2 shuttles",
                "Autostrut -> Grandparent",
            ],
            why="Provides 750 u MonoPropellant for autonomous Mod 2B self-assembly docking onto Mod 2A, then stays on-station as a dedicated forward MP reserve for Helios 2.",
            fill_color="#fef3c7",
            stroke_color="#b45309",
        )
    )

    # 7. RC-L01 Remote Guidance Unit (ROOT control core, 4k EC, 1.5 kNm)
    y_probe, y = stack_up("probeStackLarge", y)
    assert abs(y_probe - 19.839) < 1e-4 and abs(y - 20.029) < 1e-4, (y_probe, y)
    parts.append(
        make_part_entry(
            idx,
            pid="m2b_probe_rcl01",
            callout=7,
            part_name="probeStackLarge",
            pos3d=[0.0, y_probe, 0.0],
            rot3d_deg=[0.0, 0.0, 0.0],
            symmetry="1× (2.5 m Probe Core — Recommended VAB ROOT)",
            resources={"ElectricCharge": 4000.0},
            fuel_config="4,000 EC • 1.5 kNm Reaction Wheel • Full SAS Prograde/Target Hold for Uncrewed Assembly",
            paw_tweaks=[
                "Set RC-L01 as VAB ROOT part (or subassembly attach via bottom Grande); verify navball Control From Here before ascent",
                "Provides 4,000 EC buffer for standalone orbital transit prior to docking with B.A.S. solar bus",
            ],
            why="Full-capability 2.5 m probe core giving Mod 2B autonomous launch, rendezvous, and docking control plus 4,000 EC transit battery reserve.",
            fill_color="#fde68a",
            stroke_color="#92400e",
        )
    )

    # 8. PPD-PAS Adapter (2.5 m -> 1.25 m conical docking collar)
    y_adp125, y = stack_up("sspx-adapter-125-25-2", y)
    assert abs(y_adp125 - 20.1131) < 1e-4 and abs(y - 21.0231) < 1e-4, (y_adp125, y)
    parts.append(
        make_part_entry(
            idx,
            pid="m2b_adapter_25_125",
            callout=8,
            part_name="sspx-adapter-125-25-2",
            pos3d=[0.0, y_adp125, 0.0],
            rot3d_deg=[0.0, 0.0, 0.0],
            symmetry="1× (2.5 m -> 1.25 m Pressurized Docking Cone)",
            fuel_config="Pressurized 2.5 m to 1.25 m Conical Collar Mounting Helios 2 Berth & 4× Target Floodlights",
            paw_tweaks=[
                "Variant: Insulated; hosts 4× angled Illuminator Mk1 docking spotlights at 45° diagonals",
                "Autostrut -> Grandparent",
            ],
            why="Tapered pressurized docking collar stepping cleanly down to the 1.25 m Clamp-O-Tron berth with wide field-of-view clearance around Helios 2's Vulture nose.",
            fill_color="#cbd5e1",
            stroke_color="#475569",
        )
    )

    # 9. Clamp-O-Tron Docking Port (size1 — PRIMARY Helios 2 BERTH)
    y_berth_orig, y_berth_face = stack_up("dockingPort2", y)
    assert abs(y_berth_orig - 21.0231) < 1e-4 and abs(y_berth_face - 21.3060) < 1e-4, (
        y_berth_orig,
        y_berth_face,
    )
    parts.append(
        make_part_entry(
            idx,
            pid="m2b_berth_helios2",
            callout=9,
            part_name="dockingPort2",
            pos3d=[0.0, y_berth_orig, 0.0],
            rot3d_deg=[0.0, 0.0, 0.0],
            symmetry="1× (Top Axial Berth — PRIMARY Helios 2 Terminal)",
            fuel_config="1.25 m Clamp-O-Tron (size1) • Matches Helios 2 mk4nose-docking • Mate Face Local Y=21.3060 m (World Z=-35.474 m)",
            paw_tweaks=[
                "PRIMARY HELIOS 2 BERTH (size1): exact mate for Helios 2's extendable Mk4 Vulture nose docking port",
                "Set Fuel Crossfeed = OFF by default until post-docking propellant transfer is intentionally commanded",
            ],
            why="Unobstructed axial size1 primary docking berth projecting Helios 2's 37 m wingspan 37.7 m forward of the PXL-E centrifuge ring and 63.4 m clear of the solar truss.",
            fill_color="#38bdf8",
            stroke_color="#0369a1",
        )
    )

    # ------------------------------------------------------------------
    # 2. Radial Docking-Terminal Hardware (Strictly Radial <= 1.60 m!)
    # ------------------------------------------------------------------

    # 10-13. 4x RV-105x5 5-Way Aero RCS Blocks on FL-R750 (r=1.250 m, cardinal ±X/±Z)
    rcs_specs = [
        ("m2b_rcs_px", "+X Starboard", [1.25, y_rcs_tank, 0.0], [0.0, 180.0, 0.0]),
        ("m2b_rcs_mx", "-X Port", [-1.25, y_rcs_tank, 0.0], [0.0, 0.0, 0.0]),
        ("m2b_rcs_pz", "+Z Dorsal/Nadir", [0.0, y_rcs_tank, 1.25], [0.0, -90.0, 0.0]),
        ("m2b_rcs_mz", "-Z Ventral/Zenith", [0.0, y_rcs_tank, -1.25], [0.0, 90.0, 0.0]),
    ]
    for idx_r, (pid, label, pos, rot) in enumerate(rcs_specs, start=1):
        _, r_max, _, _ = _world_mesh_extents(idx, "rcsblock-aero-5way-1", pos, rot)
        assert r_max <= 1.60, f"{pid} exceeds 1.6m radius: {r_max}"
        parts.append(
            make_part_entry(
                idx,
                pid=pid,
                callout=10,
                part_name="rcsblock-aero-5way-1",
                pos3d=pos,
                rot3d_deg=rot,
                symmetry=f"{idx_r}/4× Radial Cardinal on FL-R750 ({label}, r=1.25 m)",
                fuel_config="5-Way Shrouded Aero RCS Quad • 6-DOF Translation & Fine Attitude for Autonomous IF-HAB-FORE Docking",
                paw_tweaks=[
                    "Mount in 4× radial symmetry at FL-R750 mid-belt (r=1.25 m, max extent 1.36 m <= 1.60 m)",
                    "Leave Fore/Aft + Translate enabled for self-docking; disable Pitch/Yaw/Roll after permanent station integration",
                ],
                why="Provides crisp 6-DOF autonomous translation during Kronos 1 orbital delivery and final soft-docking onto Mod 2A without intruding on Helios 2 clearance.",
                fill_color="#f8fafc",
                stroke_color="#64748b",
            )
        )

    # 14-17. 4x Illuminator Mk1 Spotlights angled forward around PPD-PAS (45° diagonals)
    # Local spotLight1_v2: mounting base at (0, +0.012, -0.214), outward=+Z, lens normal=(0, -0.969, +0.233).
    # Flip [0,0,180] (-Y -> +Y forward) then tilt -25 deg around X -> beam_y=+0.977, radial convergence=-0.198 (~11.5 deg inward onto Helios 2 nose).
    q_flip = tuple(unity_euler_to_three_quat(0.0, 0.0, 180.0))
    q_tilt = quat_from_axis_angle((1.0, 0.0, 0.0), -25.0)
    q_spot_base = quat_normalize(quat_mul(q_tilt, q_flip))
    r_spot_attach = 1.00
    y_spot_attach = round(y_adp125 + 0.3669, 4)  # 20.4800 m (PPD-PAS cone r=1.010 m)
    spot_quads = [
        ("m2b_spot_ne", "+X/+Z (45°)", 45.0),
        ("m2b_spot_se", "+X/-Z (135°)", 135.0),
        ("m2b_spot_sw", "-X/-Z (225°)", 225.0),
        ("m2b_spot_nw", "-X/+Z (315°)", 315.0),
    ]
    for idx_s, (pid, label, az) in enumerate(spot_quads, start=1):
        q_az = quat_from_axis_angle((0.0, 1.0, 0.0), az)
        q = quat_normalize(quat_mul(q_az, q_spot_base))
        rot = three_quat_to_unity_euler(q)
        ar = math.radians(az)
        ax = r_spot_attach * math.sin(ar)
        azw = r_spot_attach * math.cos(ar)
        off = quat_rotate_vec(q, (0.0, 0.012, -0.214))
        pos = [round(ax - off[0], 5), round(y_spot_attach - off[1], 5), round(azw - off[2], 5)]
        _, r_max, _, _ = _world_mesh_extents(idx, "spotLight1_v2", pos, rot)
        assert r_max <= 1.60, f"{pid} exceeds 1.6m radius: {r_max}"
        parts.append(
            make_part_entry(
                idx,
                pid=pid,
                callout=11,
                part_name="spotLight1_v2",
                pos3d=pos,
                rot3d_deg=rot,
                symmetry=f"{idx_s}/4× Radial Diagonal on PPD-PAS ({label}, Angled Forward)",
                fuel_config="Forward-Canted Docking Floodlight • Converges ~5 m Ahead of size1 Ring to Illuminate Helios 2 Nose Target",
                paw_tweaks=[
                    "Mount in 4× radial symmetry on PPD-PAS cone at 45° diagonals (max radius 1.37 m <= 1.60 m)",
                    "Angle ~11.5° inward toward centerline; bind to Lights / AG8 for nightside Helios 2 approaches",
                ],
                why="Eliminates orbital eclipse shadows on the docking collar and Helios 2 Vulture nose during dark-side approaches and manual final docking.",
                fill_color="#fef08a",
                stroke_color="#ca8a04",
            )
        )

    # 18-21. 4x Navigation Light Mk1 Beacon Markers along PPD-A1 (flush at r=1.150 m on smooth 45° diagonals)
    nav_specs = [
        ("m2b_nav_fore_ne", "Fore +X/+Z (45°)", 45.0, 17.75),
        ("m2b_nav_fore_sw", "Fore -X/-Z (225°)", 225.0, 17.75),
        ("m2b_nav_aft_se", "Aft +X/-Z (135°)", 135.0, 15.65),
        ("m2b_nav_aft_nw", "Aft -X/+Z (315°)", 315.0, 15.65),
    ]
    for idx_n, (pid, label, az, y_nav) in enumerate(nav_specs, start=1):
        q = quat_from_axis_angle((0.0, 1.0, 0.0), az)
        rot = three_quat_to_unity_euler(q)
        ar = math.radians(az)
        pos = [round(1.15 * math.sin(ar), 5), y_nav, round(1.15 * math.cos(ar), 5)]
        _, r_max, _, _ = _world_mesh_extents(idx, "navLight1", pos, rot)
        assert r_max <= 1.60, f"{pid} exceeds 1.6m radius: {r_max}"
        parts.append(
            make_part_entry(
                idx,
                pid=pid,
                callout=12,
                part_name="navLight1",
                pos3d=pos,
                rot3d_deg=rot,
                symmetry=f"{idx_n}/4× Staggered Corridor Beacon on PPD-A1 ({label}, r=1.15 m)",
                fuel_config="Strobe Approach Beacon • Fore/Aft Corridor Depth-Perception Markers Along PPD-A1",
                paw_tweaks=[
                    "Mount flush on PPD-A1 smooth diagonal hull panels (r=1.15 m; clear of recessed ±X window strips; max radius 1.23 m)",
                    "Set Fore pair Steady White/Cyan and Aft pair Slow Blink Amber for instant approach range/roll cueing",
                ],
                why="Gives approaching Helios 2 pilots unambiguous roll orientation and axial corridor depth cues along the 3.89 m PPD-A1 boom.",
                fill_color="#86efac",
                stroke_color="#15803d",
            )
        )

    # 22-23. 2x Communotron 16-S Fixed Omni Antennas on RC-L01 (±X, horizontal circumferential mount)
    ant_specs = [
        ("m2b_comm_16s_px", "+X Starboard", 1.0),
        ("m2b_comm_16s_mx", "-X Port", -1.0),
    ]
    for idx_a, (pid, label, sign) in enumerate(ant_specs, start=1):
        q1 = quat_from_axis_angle((0.0, 1.0, 0.0), 90.0)
        q2 = quat_from_axis_angle((0.0, 0.0, 1.0), -90.0 * sign)
        q = quat_normalize(quat_mul(q2, q1))
        rot = three_quat_to_unity_euler(q)
        off = quat_rotate_vec(q, (0.0, -0.05, 0.0))
        pos = [
            round(sign * 1.285 - off[0], 5),
            round(y_probe - off[1], 5),
            round(0.0 - off[2], 5),
        ]
        _, r_max, y_min, y_max = _world_mesh_extents(idx, "SurfAntenna", pos, rot)
        assert r_max <= 1.60, f"{pid} exceeds 1.6m radius: {r_max}"
        assert y_min >= 19.65 and y_max <= 20.03, f"{pid} exits RC-L01 height band: {[y_min, y_max]}"
        parts.append(
            make_part_entry(
                idx,
                pid=pid,
                callout=13,
                part_name="SurfAntenna",
                pos3d=pos,
                rot3d_deg=rot,
                symmetry=f"{idx_a}/2× Opposite Flush Omni on RC-L01 ({label}, r=1.285 m)",
                fuel_config="250k Fixed Omni DIRECT (Aero-Proof, Never Snaps) • Uninterrupted LKO Assembly & Helios 2 Telemetry Link",
                paw_tweaks=[
                    "Mount horizontally flush along RC-L01 rim at ±X (Y=19.84 m, stays strictly within RC-L01 band; max radius 1.49 m <= 1.60 m)",
                    "Zero deployment required — maintains constant KSC / relay CommNet link through launch, fairing drop, and docking",
                ],
                why="Dual opposing aero-proof omni antennas guarantee zero-blind-spot CommNet control during standalone Kronos 1 delivery and close-range Helios 2 docking.",
                fill_color="#f8fafc",
                stroke_color="#475569",
            )
        )

    # ------------------------------------------------------------------
    # 3. Verify Masses, CoM Symmetry, and World Berth Coordinates
    # ------------------------------------------------------------------
    dry_total = round(sum(p["dry_mass_t"] * p["count"] for p in parts), 4)
    fuel_total = round(sum(p["fuel_mass_t"] * p["count"] for p in parts), 4)
    wet_total = round(dry_total + fuel_total, 4)
    cost_total = sum(p["cost"] * p["count"] for p in parts)

    # Check lateral CoM offset
    wx = sum((p["dry_mass_t"] + p["fuel_mass_t"]) * p["pos3d"][0] for p in parts) / wet_total
    wz = sum((p["dry_mass_t"] + p["fuel_mass_t"]) * p["pos3d"][2] for p in parts) / wet_total
    wy = sum((p["dry_mass_t"] + p["fuel_mass_t"]) * p["pos3d"][1] for p in parts) / wet_total
    lat_com_mm = round(math.hypot(wx, wz) * 1000.0, 2)
    assert lat_com_mm < 0.1, f"Lateral CoM offset too large: {lat_com_mm} mm"

    # Check world Helios 2 berth coordinates via compose_pose at IF-HAB-FORE
    world_berth_pos_raw, _ = compose_pose(
        (0.0, 0.0, -14.168), [90.0, 0.0, 0.0], (0.0, round(y_berth_face, 4), 0.0), [0.0, 0.0, 0.0]
    )
    world_berth_pos = [0.0 if abs(v) < 1e-4 else round(v, 4) for v in world_berth_pos_raw]
    q_world = tuple(unity_euler_to_three_quat(90.0, 0.0, 0.0))
    world_berth_dir = [0.0 if abs(v) < 1e-4 else round(v, 4) for v in quat_rotate_vec(q_world, (0.0, 1.0, 0.0))]

    # RCS-only translational delta-v (Isp ~240 s for RV-105x5)
    rcs_dv_ms = round(240.0 * 9.80665 * math.log(wet_total / dry_total))

    bp: dict[str, Any] = {
        "schema_version": 1,
        "mode": "vab",
        "id": "bas_mod_2b_centrifuge_berth",
        "name": "B.A.S. Mod 2B — Centrifuge & Helios 2 Docking Terminal",
        "designation": "OOPS-BAS-M2B",
        "subtitle": (
            f"Launch 3 (Kronos 1 <= 57 t) • {len(parts)} Parts • {dry_total:.2f} t Dry / {wet_total:.2f} t Wet "
            f"• 18 Crew (14 PXL-E 'Mercury' 24.28 m Ring + 4 PPD-24 'Panorama') "
            f"• 750 MP / 4k EC • Primary Helios 2 size1 Berth (Y=21.31 m / World Z=-35.47 m)"
        ),
        "program": "B.A.S. (OOPS-BAS-01)",
        "facility": "VAB",
        "gravity_ms2": 9.80665,
        "docking_contract": {
            "module_id": "bas_mod_2b_centrifuge_berth",
            "parent_interface": "IF-HAB-FORE",
            "parent_module": "mod_2a_hab_eclss",
            "port_part": "restock-docking-375-1",
            "nodeType": "size3",
            "child_mate_local_pos": [0.0, 0.0, 0.0],
            "child_mate_local_dir": [0.0, -1.0, 0.0],
            "world_mate_face_pos": [0.0, 0.0, -14.168],
            "world_rot3d_deg": [90.0, 0.0, 0.0],
            "exposed_interfaces": [],
            "visiting_berths": [
                {
                    "berth_id": "BERTH-HELIOS-2",
                    "name": "Helios 2 Primary Docking Terminal",
                    "port_part": "dockingPort2",
                    "nodeType": "size1",
                    "local_pos": [0.0, round(y_berth_face, 4), 0.0],
                    "local_dir": [0.0, 1.0, 0.0],
                    "world_pos": world_berth_pos,
                    "world_dir": world_berth_dir,
                    "assigned_ship": "Helios 2 Mk4 SSTO (mk4nose-docking, 33.1 m long, 34-37 m span)",
                    "clearance_notes": (
                        "Unobstructed axial -Z berth: Helios 2 wings at Z=-61.4 m sit 37.7 m forward of PXL-E ring "
                        "and 63.4 m forward of solar truss with 360-deg roll clearance; all boom appendages <= 1.49 m radius."
                    ),
                }
            ],
        },
        "dimensions": {
            "length_m": round(y_berth_face, 4),
            "standing_height_m": round(y_berth_face, 4),
            "core_diameter_m": 3.75,
            "boom_diameter_m": 2.5,
            "boom_max_appendage_radius_m": 1.486,
            "stowed_diameter_m": 4.037,
            "deployed_centrifuge_diameter_m": 24.282,
            "helios2_berth_y_m": round(y_berth_face, 4),
            "com_y_wet_m": round(wy, 3),
            "com_lateral_offset_mm": lat_com_mm,
            "kronos1_lko_cap_t": 57.0,
            "crew_capacity_stowed": 4,
            "crew_capacity_deployed": 18,
            "soil_recycler_capacity": 14,
            "electric_charge_ec": 4000,
            "monopropellant_u": 750,
            "reaction_wheel_knm": 1.5,
            "total_cost_funds": cost_total,
        },
        "staging": [
            {
                "stage": 0,
                "name": "B.A.S. Mod 2B — Standalone Orbital Centrifuge & Helios 2 Terminal (Launch 3 on Kronos 1)",
                "engine": "4× RV-105x5 5-Way Aero RCS Blocks on FL-R750 (240 s Vac Isp, 6-DOF Autonomous Rendezvous & Soft-Dock)",
                "propellant": "750 u MonoPropellant (3.000 t in FL-R750) • 4,000 EC (RC-L01) • 0/700 Soil Buffer (PXL-E)",
                "wet_mass_t": wet_total,
                "burnout_mass_t": dry_total,
                "dry_mass_t": dry_total,
                "vac_dv_ms": rcs_dv_ms,
                "kerbin_twr": 0.0,
                "crew_capacity_deployed": 18,
                "helios2_berth_local_y_m": round(y_berth_face, 4),
            }
        ],
        "views": {
            "side": {
                "title": "B.A.S. MOD 2B — PXL-E CENTRIFUGE & HELIOS 2 DOCKING TERMINAL (VAB STACK)",
                "subtitle": (
                    f"{len(parts)} Parts • {dry_total:.2f} t Dry / {wet_total:.2f} t Wet (Kronos 1 <= 57 t) "
                    f"• 21.31 m Tall × 24.28 m Deployed Ring • 18 Crew • Helios 2 Berth @ Y=21.306 m"
                ),
                "y_min": -13.5,
                "y_max": 13.5,
                "z_min": -1.0,
                "z_max": 22.5,
            }
        },
        "checklist": [
            {
                "id": "m2b_core_stack",
                "title": "Assemble 9-Part Upright VAB Spine (Grande -> PXL-E -> Panorama -> Boom -> Berth)",
                "detail": (
                    "Start with RC-L01 Remote Guidance Unit (ROOT) or bottom-up from inverted Clamp-O-Tron 'Grande' "
                    "(node_stack_top facing DOWN at Y=0.000 m for IF-HAB-FORE). Stack upward: PXL-E 'Mercury' Centrifuge "
                    "(stowed, Soil=0/700) -> PXL-2A Conical Adapter (White) -> PPD-24 'Panorama' (0/4 crew at launch) -> "
                    "PPD-A1 Crew Tube -> FL-R750 (750/750 MP) -> RC-L01 (4,000 EC) -> PPD-PAS Adapter -> Clamp-O-Tron "
                    "Docking Port (size1, mating face Y=21.306 m)."
                ),
            },
            {
                "id": "m2b_rcs_and_comms",
                "title": "Mount 4× RV-105x5 RCS on FL-R750 & 2× Communotron 16-S on RC-L01",
                "detail": (
                    "Attach 4× RV-105x5 5-way aero RCS blocks in 4× radial symmetry on the FL-R750 belt (r=1.25 m, cardinal ±X/±Z). "
                    "Attach 2× Communotron 16-S horizontally flush on opposite ±X sides of RC-L01 (Y=19.84 m) so they stay strictly "
                    "inside the RC-L01 vertical band and <= 1.49 m radius."
                ),
            },
            {
                "id": "m2b_lights_and_beacons",
                "title": "Install 4× Forward Docking Spotlights (PPD-PAS) & 4× Strobe Beacons (PPD-A1)",
                "detail": (
                    "Attach 4× Illuminator Mk1 spotlights at 45° diagonals on the PPD-PAS conical shoulder (Y=20.48 m), canted forward "
                    "and ~11.5° inward to converge on an approaching Helios 2 nose collar. Attach 4× Navigation Light Mk1 beacons flush "
                    "on PPD-A1's smooth 45° hull diagonals (fore pair at Y=17.75 m, aft pair at Y=15.65 m; clear of recessed ±X windows)."
                ),
            },
            {
                "id": "m2b_fairing_and_docking",
                "title": "Verify CoM, Autostruts, Kronos 1 5.0 m Fairing & Post-Dock Centrifuge Inflate",
                "detail": (
                    "Verify 0.00 mm lateral CoM offset, 25.61 t wet mass (<< 57 t Kronos 1 cap), and Autostrut -> Grandparent across "
                    "the boom. Keep PXL-E 'Mercury' STOWED inside Kronos 1's 5.0 m fairing during ascent; mount on a 3.75 m decoupler "
                    "below the inverted Grande port (Crossfeed OFF). Inflate and spin up PXL-E only after rigid mate to IF-HAB-FORE."
                ),
            },
        ],
        "parts": parts,
    }
    return bp


def main() -> int:
    bp = build_mod_2b()
    OUT_JSON.write_text(json.dumps(bp, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Create relative symlink docs/blueprints/bas_mod_2b_centrifuge_berth.json -> bas/mod_2b_centrifuge_berth.json
    target_rel = Path("bas") / OUT_JSON.name
    if SYMLINK_JSON.is_symlink() or SYMLINK_JSON.exists():
        SYMLINK_JSON.unlink()
    SYMLINK_JSON.symlink_to(target_rel)

    n_parts, errors = verify_module_unlocked_and_meshes(OUT_JSON)
    dims = bp["dimensions"]
    stg = bp["staging"][0]
    berth = bp["docking_contract"]["visiting_berths"][0]
    print(f"Wrote {OUT_JSON} and symlink {SYMLINK_JSON} -> {target_rel}")
    print(
        f"Parts={n_parts} | Dry={stg['dry_mass_t']:.3f} t | Wet={stg['wet_mass_t']:.3f} t "
        f"| Cost=${dims['total_cost_funds']:,} | LatCoM={dims['com_lateral_offset_mm']:.2f} mm"
    )
    print(
        f"Helios 2 Berth: local={berth['local_pos']} dir={berth['local_dir']} "
        f"| world={berth['world_pos']} dir={berth['world_dir']}"
    )
    if errors:
        print("ERRORS:", errors)
        return 1
    print("verify_module_unlocked_and_meshes(): OK (0 locked parts, 0 fallbacks)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
