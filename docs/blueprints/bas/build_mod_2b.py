#!/usr/bin/env python3
"""Build and verify B.A.S. v2 Mod 2B (PXL-F 'Pilgrim' Centrifuge & Full 3.75 m Helios 2 Terminal)."""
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

WORLD_IF_HAB_FORE = (0.0, 0.0, -11.255)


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

    def stack_up(part_name: str, cursor_y: float, *, inverted: bool = False) -> tuple[float, float]:
        sp = idx.resolve(part_name)
        assert sp is not None, f"Missing part {part_name}"
        top_y = get_node_y(sp, "top")
        bot_y = get_node_y(sp, "bottom")
        if inverted:
            origin_y = cursor_y + top_y
            next_y = origin_y - bot_y
        else:
            origin_y = cursor_y - bot_y
            next_y = origin_y + top_y
        return round(origin_y, 5), round(next_y, 5)

    # ------------------------------------------------------------------
    # 1. Full 3.75 m Upright VAB Stack (IF-HAB-FORE @ Y=0.000 -> Helios 2 Berth @ Y=13.7449)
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
            fuel_config="3.75 m 'Grande' (size3) Mating Port • Ring Face at Local Y=0.000 m (-Y) • FreeIva Passable",
            paw_tweaks=[
                "Mount inverted at bottom of PXL-F 'Pilgrim' (node_stack_top facing -Y at Y=0.000 m)",
                "Enable Fuel Crossfeed = ON after docking to Mod 2A (IF-HAB-FORE); Autostrut -> Grandparent",
            ],
            why="Structural 3.75 m Clamp-O-Tron 'Grande' (size3) rigid mating collar locking Mod 2B onto Mod 2A (IF-HAB-FORE).",
            fill_color="#94a3b8",
            stroke_color="#475569",
        )
    )

    # 2. PXL-F 'Pilgrim' Extensible Centrifuge (10 deployed crew, 18.03/20.04 m deployed ring, 11.25 t, SoilRecycler(10), FreeIva!)
    y_cent, y = stack_up("sspx-expandable-centrifuge-375-2", y)
    assert abs(y_cent - 3.178) < 1e-4 and abs(y - 7.920) < 1e-4, (y_cent, y)
    ring_y_aft = round(y_cent + 2.697, 3)   # 5.875 m
    ring_y_fore = round(y_cent + 4.461, 3)  # 7.639 m
    parts.append(
        make_part_entry(
            idx,
            pid="m2b_centrifuge_pilgrim",
            callout=2,
            part_name="sspx-expandable-centrifuge-375-2",
            pos3d=[0.0, y_cent, 0.0],
            rot3d_deg=[0.0, 0.0, 0.0],
            symmetry="1× (3.75 m Core Spine — 18.03 m / 20.04 m Tip-to-Tip Deployed Ring)",
            resources={"Soil": 0.0},
            fuel_mass_t=0.0,
            fuel_config="10 Deployed Crew • Compact 11.25 t Counter-Balanced Spin-G Ring • SoilRecycler (10 Crew, 0/500 Soil) • FreeIva Top/Bottom + 3 Spokes",
            paw_tweaks=[
                "Launch STOWED (5.53 m envelope) inside Kronos 1 5.0 m fairing (5.8 m flare); inflate & spin up ONLY after docking to IF-HAB-FORE",
                "Keep Soil buffer 0/500 at launch; deploy centrifuge to unlock FreeIva ring hatches (requireDeploy=true)",
                "Enable Autostrut -> Grandparent on PXL-F core hub",
            ],
            why="Sleek 11.25 t artificial-gravity centrifuge (PXL-F 'Pilgrim') expanding B.A.S. v2 by 10 spin-G quarters and SoilRecycler(10) with compact 5.53 m launch stowage.",
            fill_color="#e2e8f0",
            stroke_color="#334155",
        )
    )

    # 3. PXL-2 'Shelter' Full 3.75 m Forward Arrival Lounge (6 crew, SoilRecycler(6), FreeIva top & bottom + EVA hatch!)
    # Replaces v1's 2.5 m PPD-24 'Panorama' + PPD-A1 snout with a full 3.75 m pressurized vestibule!
    # (PXL-9 'Vista' has bottom-only FreeIva hatch -> placed as Zenith Observatory Dome on Mod 3A instead!)
    y_shelter, y = stack_up("sspx-habitation-375-2", y)
    assert abs(y_shelter - 8.893) < 1e-4 and abs(y - 9.866) < 1e-4, (y_shelter, y)
    parts.append(
        make_part_entry(
            idx,
            pid="m2b_vestibule_shelter",
            callout=3,
            part_name="sspx-habitation-375-2",
            pos3d=[0.0, y_shelter, 0.0],
            rot3d_deg=[0.0, 0.0, 0.0],
            symmetry="1× (Full 3.75 m Forward Crew Vestibule & Arrival Lounge)",
            resources={"Soil": 0.0},
            fuel_config="6 Crew Seats • Full 3.75 m Arrival Vestibule • SoilRecycler(6) • FreeIva Top & Bottom + EVA Airlock",
            paw_tweaks=[
                "Launch uncrewed (0/6) with 0/300 Soil; Variant: White",
                "Provides full 3.75 m FreeIva-passable arrival lounge directly ahead of Pilgrim (replaces 2.5 m PPD-24/PPD-A1 snout)",
            ],
            why="Full 3.75 m pressurized arrival lounge with both axial FreeIva hatches and crew transfer room directly ahead of Pilgrim.",
            fill_color="#bae6fd",
            stroke_color="#0369a1",
        )
    )

    # 4. PXL-3 'Asylum' Full 3.75 m Docking Vestibule & Integrated 1,500 MP Tank (6 crew, SoilRecycler(6), 750 EC, 100% FreeIva!)
    # Eliminates v1's 2.5 m FL-R750 RCSTank1-2 (zero VAB FreeIva B9 toggle needed!)
    y_asylum, y = stack_up("sspx-habitation-375-3", y)
    assert abs(y_asylum - 10.839) < 1e-4 and abs(y - 11.812) < 1e-4, (y_asylum, y)
    parts.append(
        make_part_entry(
            idx,
            pid="m2b_vestibule_asylum",
            callout=4,
            part_name="sspx-habitation-375-3",
            pos3d=[0.0, y_asylum, 0.0],
            rot3d_deg=[0.0, 0.0, 0.0],
            symmetry="1× (Full 3.75 m Storm Cellar & Integrated 1,500 MP Forward Reserve)",
            dry_mass_t=4.5875,
            fuel_mass_t=6.0,
            resources={"MonoPropellant": 1500.0, "ElectricCharge": 750.0, "Soil": 0.0},
            fuel_config="6 Crew | SoilRecycler(6) | 750 EC | B9 Tank = MonoPropellant (1,500 MP = 6.0 t) | 100% FreeIva Top & Bottom",
            paw_tweaks=[
                "B9 tankSwitch: MonoPropellant (1,500/1,500 MP = 6.00 t, net dry 4.588 t); launch uncrewed (0/6), 0/300 Soil",
                "Replaces 2.5 m FL-R750 — zero FreeIva B9 toggle required; doubles as forward Helios 2 MP refill tank",
            ],
            why="Extends the full 3.75 m Helios 2 entrance vestibule to 6.11 m ahead of Pilgrim's ring while storing 1,500 MP in a 100% FreeIva-passable module.",
            variant_name="MonoPropellant",
            fill_color="#fef3c7",
            stroke_color="#b45309",
        )
    )

    # 5. RC-XL001 3.75 m Remote Guidance Unit (ROOT, 30 kNm, 5,000 EC, FreeIva passthrough!)
    y_probe, y = stack_up("restock-drone-core-375-1", y)
    assert abs(y_probe - 12.008) < 1e-4 and abs(y - 12.245) < 1e-4, (y_probe, y)
    parts.append(
        make_part_entry(
            idx,
            pid="m2b_probe_rcxl001",
            callout=5,
            part_name="restock-drone-core-375-1",
            pos3d=[0.0, y_probe, 0.0],
            rot3d_deg=[0.0, 0.0, 0.0],
            symmetry="1× (3.75 m Probe Core — VAB ROOT)",
            resources={"ElectricCharge": 5000.0},
            fuel_config="5,000 EC • 30 kNm Reaction Wheel • Full SAS Autonomy • FreeIva Passthrough",
            paw_tweaks=[
                "Set RC-XL001 as VAB ROOT part for uncrewed Kronos 1 launch and IF-HAB-FORE docking",
                "Control from bottom m2b_aft_dock_grande during final approach to Mod 2A",
            ],
            why="Full 3.75 m probe core giving Mod 2B autonomous launch/docking control, +30 kNm CMG authority, and 5,000 EC with native FreeIva pass-through.",
            fill_color="#fde68a",
            stroke_color="#92400e",
        )
    )

    # 6. Compact 3.75 m -> 2.5 m Conical Nose Collar: PXL-2A (0.949 m, modeled FreeIva IVA tunnel!)
    y_adp375, y = stack_up("sspx-adapter-25-375-1", y)
    assert abs(y_adp375 - 12.381) < 1e-4 and abs(y - 13.194) < 1e-4, (y_adp375, y)
    parts.append(
        make_part_entry(
            idx,
            pid="m2b_nose_adapter_375_25",
            callout=6,
            part_name="sspx-adapter-25-375-1",
            pos3d=[0.0, y_adp375, 0.0],
            rot3d_deg=[0.0, 0.0, 0.0],
            symmetry="1× (Compact 3.75 m -> 2.5 m Conical Nose Cap)",
            fuel_config="Pressurized 3.75->2.5 m Conical Cap (0.95 m) • FreeIva IVA Ladder Tunnel • Hosts 4× Forward Docking Spotlights",
            paw_tweaks=["Variant: White; hosts 4× forward-aimed Illuminator Mk1 spotlights at 45° diagonals"],
            why="Sleek compact 0.95 m conical transition capping the full 3.75 m forward entrance down to the Helios 2 nose docking collar.",
            fill_color="#cbd5e1",
            stroke_color="#475569",
        )
    )

    # 7. Compact 2.5 m -> 1.25 m Flat Adapter: PPD-PAS Flat (0.268 m, FreeIva passthrough!)
    y_adp125, y = stack_up("sspx-adapter-125-25-1", y)
    assert abs(y_adp125 - 13.278) < 1e-4 and abs(y - 13.462) < 1e-4, (y_adp125, y)
    parts.append(
        make_part_entry(
            idx,
            pid="m2b_nose_adapter_25_125",
            callout=7,
            part_name="sspx-adapter-125-25-1",
            pos3d=[0.0, y_adp125, 0.0],
            rot3d_deg=[0.0, 0.0, 0.0],
            symmetry="1× (Compact 2.5 m -> 1.25 m Flat Nose Collar)",
            fuel_config="Low-Profile 0.27 m 2.5->1.25 m Flat Adapter • FreeIva Passthrough (top/bottom)",
            paw_tweaks=["Autostrut -> Grandparent"],
            why="Ultra-compact 27 cm FreeIva-passable step down to the 1.25 m Clamp-O-Tron Helios 2 nose port.",
            fill_color="#cbd5e1",
            stroke_color="#475569",
        )
    )

    # 8. Clamp-O-Tron Docking Port (size1 — PRIMARY Helios 2 BERTH @ Y=13.7449 / World Z=-25.000 m!)
    y_berth_orig, y_berth_face = stack_up("dockingPort2", y)
    assert abs(y_berth_orig - 13.462) < 1e-4 and abs(y_berth_face - 13.7449) < 1e-4, (y_berth_orig, y_berth_face)
    parts.append(
        make_part_entry(
            idx,
            pid="m2b_berth_helios2",
            callout=8,
            part_name="dockingPort2",
            pos3d=[0.0, y_berth_orig, 0.0],
            rot3d_deg=[0.0, 0.0, 0.0],
            symmetry="1× (Top Axial Berth — PRIMARY Helios 2 Terminal)",
            fuel_config=f"1.25 m Clamp-O-Tron (size1) • Matches Helios 2 mk4nose-docking • Local Y={y_berth_face:.4f} m / World Z=-25.000 m • FreeIva Passable",
            paw_tweaks=[
                "PRIMARY HELIOS 2 BERTH (size1): exact mate for Helios 2's extendable Mk4 nose docking port",
                "Disable Fuel Crossfeed by default until refueling transfer is intentionally commanded",
            ],
            why="Unobstructed full-3.75 m-backed axial size1 primary terminal projecting Helios 2's nose 6.11 m ahead of Pilgrim's ring and wings 28.1 m clear with 360° roll freedom.",
            fill_color="#38bdf8",
            stroke_color="#0369a1",
        )
    )

    # ------------------------------------------------------------------
    # 2. Radial Docking-Terminal Hardware (Strictly flush on 3.75 m vestibule!)
    # ------------------------------------------------------------------
    # 9-12. 4× RV-105x5 5-Way Aero RCS Blocks on PXL-3 'Asylum' cardinal ±X/±Z (R = 1.910 m)
    r_rcs = 1.910
    rcs_specs = [
        ("m2b_rcs_px", "+X Starboard", [r_rcs, y_asylum, 0.0], [0.0, 180.0, 0.0]),
        ("m2b_rcs_mx", "-X Port", [-r_rcs, y_asylum, 0.0], [0.0, 0.0, 0.0]),
        ("m2b_rcs_pz", "+Z Zenith", [0.0, y_asylum, r_rcs], [0.0, -90.0, 0.0]),
        ("m2b_rcs_mz", "-Z Nadir", [0.0, y_asylum, -r_rcs], [0.0, 90.0, 0.0]),
    ]
    for idx_r, (pid, label, pos, rot) in enumerate(rcs_specs, start=1):
        parts.append(
            make_part_entry(
                idx,
                pid=pid,
                callout=9,
                part_name="rcsblock-aero-5way-1",
                pos3d=pos,
                rot3d_deg=rot,
                symmetry=f"{idx_r}/4× Radial Cardinal on PXL-3 'Asylum' ({label}, r=1.91 m)",
                fuel_config="5-Way Shrouded Aero RCS Quad • 6-DOF Translation for Autonomous IF-HAB-FORE Docking",
                paw_tweaks=["Mount in 4× cardinal symmetry on PXL-3 'Asylum'; disable RCS after rigid mate"],
                why="Provides smooth 6-DOF autonomous translation for docking Mod 2B onto Mod 2A without protruding past the 3.75 m hull profile.",
                fill_color="#f8fafc",
                stroke_color="#64748b",
            )
        )

    # 13-16. 4× Illuminator Mk1 Spotlights angled forward around PXL-2A conical nose cap (45° diagonals)
    q_flip = tuple(unity_euler_to_three_quat(0.0, 0.0, 180.0))
    q_tilt = quat_from_axis_angle((1.0, 0.0, 0.0), -22.0)
    q_spot_base = quat_normalize(quat_mul(q_tilt, q_flip))
    r_spot_attach = 1.54  # PXL-2A cone wall at mid-height
    y_spot_attach = round(y_adp375 + 0.35, 4)
    for idx_s, (pid, label, az) in enumerate(
        (
            ("m2b_spot_ne", "+X/+Z (45°)", 45.0),
            ("m2b_spot_se", "+X/-Z (135°)", 135.0),
            ("m2b_spot_sw", "-X/-Z (225°)", 225.0),
            ("m2b_spot_nw", "-X/+Z (315°)", 315.0),
        ),
        start=1,
    ):
        q_az = quat_from_axis_angle((0.0, 1.0, 0.0), az)
        q = quat_normalize(quat_mul(q_az, q_spot_base))
        rot = three_quat_to_unity_euler(q)
        ar = math.radians(az)
        ax = r_spot_attach * math.sin(ar)
        azw = r_spot_attach * math.cos(ar)
        off = quat_rotate_vec(q, (0.0, 0.012, -0.214))
        pos = [round(ax - off[0], 5), round(y_spot_attach - off[1], 5), round(azw - off[2], 5)]
        parts.append(
            make_part_entry(
                idx,
                pid=pid,
                callout=10,
                part_name="spotLight1_v2",
                pos3d=pos,
                rot3d_deg=rot,
                symmetry=f"{idx_s}/4× Radial Diagonal on PXL-2A Cone ({label}, Angled Forward)",
                fuel_config="Forward-Canted Docking Floodlight Illuminating Helios 2 Nose Approach Cone",
                paw_tweaks=["Mount in 4× diagonal symmetry on PXL-2A cone; bind to Lights AG for eclipse approaches"],
                why="Eliminates orbital night shadows across the docking ring and Helios 2 Vulture nose during manual final docking.",
                fill_color="#fef08a",
                stroke_color="#ca8a04",
            )
        )

    # 17-20. 4× Navigation Light Mk1 Approach Beacons on RC-XL001 collar (45° diagonals, R = 1.870 m)
    for idx_n, (pid, label, az) in enumerate(
        (
            ("m2b_nav_ne", "+X/+Z Stbd-Zenith (Green)", 45.0),
            ("m2b_nav_se", "+X/-Z Stbd-Nadir (Green)", 135.0),
            ("m2b_nav_sw", "-X/-Z Port-Nadir (Red)", 225.0),
            ("m2b_nav_nw", "-X/+Z Port-Zenith (Red)", 315.0),
        ),
        start=1,
    ):
        q = quat_from_axis_angle((0.0, 1.0, 0.0), az)
        rot = three_quat_to_unity_euler(q)
        ar = math.radians(az)
        pos = [round(1.870 * math.sin(ar), 5), y_probe, round(1.870 * math.cos(ar), 5)]
        parts.append(
            make_part_entry(
                idx,
                pid=pid,
                callout=11,
                part_name="navLight1",
                pos3d=pos,
                rot3d_deg=rot,
                symmetry=f"{idx_n}/4× Diagonal Approach Beacon on RC-XL001 ({label})",
                fuel_config=f"Approach Strobe • {label} • Roll Cueing for Helios 2 Terminal",
                paw_tweaks=[f"Color: {label}; flush on RC-XL001 collar"],
                why="Gives approaching Helios 2 pilots unambiguous roll orientation and target perimeter cues in eclipse.",
                fill_color="#86efac",
                stroke_color="#15803d",
            )
        )

    # 21-22. 2× Communotron 16-S Fixed Omni Antennas on PXL-3 'Asylum' diagonals (+45° / -135°, clear of cardinal RCS)
    for idx_a, (pid, label, az) in enumerate(
        (("m2b_comm_16s_ne", "+X/+Z (45°)", 45.0), ("m2b_comm_16s_sw", "-X/-Z (225°)", 225.0)),
        start=1,
    ):
        ar = math.radians(az)
        nx, nz = math.sin(ar), math.cos(ar)
        ey = (nx, 0.0, nz)
        ex = (0.0, 1.0, 0.0)
        ez = (ex[1] * ey[2] - ex[2] * ey[1], ex[2] * ey[0] - ex[0] * ey[2], ex[0] * ey[1] - ex[1] * ey[0])
        m00, m01, m02 = ex[0], ey[0], ez[0]
        m10, m11, m12 = ex[1], ey[1], ez[1]
        m20, m21, m22 = ex[2], ey[2], ez[2]
        tr = m00 + m11 + m22
        if tr > 0.0:
            s = math.sqrt(tr + 1.0) * 2.0
            q = ((m21 - m12) / s, (m02 - m20) / s, (m10 - m01) / s, 0.25 * s)
        elif m00 > m11 and m00 > m22:
            s = math.sqrt(1.0 + m00 - m11 - m22) * 2.0
            q = (0.25 * s, (m01 + m10) / s, (m02 + m20) / s, (m21 - m12) / s)
        elif m11 > m22:
            s = math.sqrt(1.0 + m11 - m00 - m22) * 2.0
            q = ((m01 + m10) / s, 0.25 * s, (m12 + m21) / s, (m02 - m20) / s)
        else:
            s = math.sqrt(1.0 + m22 - m00 - m11) * 2.0
            q = ((m02 + m20) / s, (m12 + m21) / s, 0.25 * s, (m10 - m01) / s)
        rot = three_quat_to_unity_euler(quat_normalize(q))
        r_ant = 1.910 + 0.050
        pos = [round(r_ant * nx, 5), y_asylum, round(r_ant * nz, 5)]
        parts.append(
            make_part_entry(
                idx,
                pid=pid,
                callout=12,
                part_name="SurfAntenna",
                pos3d=pos,
                rot3d_deg=rot,
                symmetry=f"{idx_a}/2× Opposite Flush Omni on PXL-3 'Asylum' ({label})",
                fuel_config="250k Fixed Omni DIRECT (Aero-Proof, Never Snaps) • Continuous LKO Delivery & Docking Link",
                paw_tweaks=["Flush vertical dipole on PXL-3 diagonal wall; zero deployment required"],
                why="Dual opposing aero-proof omni antennas guarantee continuous CommNet during uncrewed Kronos 1 delivery and docking.",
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

    wx = sum((p["dry_mass_t"] + p["fuel_mass_t"]) * p["pos3d"][0] for p in parts) / wet_total
    wz = sum((p["dry_mass_t"] + p["fuel_mass_t"]) * p["pos3d"][2] for p in parts) / wet_total
    wy = sum((p["dry_mass_t"] + p["fuel_mass_t"]) * p["pos3d"][1] for p in parts) / wet_total
    lat_com_mm = round(math.hypot(wx, wz) * 1000.0, 2)
    assert lat_com_mm < 0.2, f"Lateral CoM offset too large: {lat_com_mm} mm"

    world_berth_pos_raw, _ = compose_pose(
        WORLD_IF_HAB_FORE, [90.0, 0.0, 0.0], (0.0, round(y_berth_face, 4), 0.0), [0.0, 0.0, 0.0]
    )
    world_berth_pos = [0.0 if abs(v) < 1e-4 else round(v, 4) for v in world_berth_pos_raw]
    q_world = tuple(unity_euler_to_three_quat(90.0, 0.0, 0.0))
    world_berth_dir = [0.0 if abs(v) < 1e-4 else round(v, 4) for v in quat_rotate_vec(q_world, (0.0, 1.0, 0.0))]

    rcs_dv_ms = round(240.0 * 9.80665 * math.log(wet_total / dry_total))
    nose_to_ring_m = round(y_berth_face - ring_y_fore, 3)

    bp: dict[str, Any] = {
        "schema_version": 1,
        "mode": "vab",
        "id": "bas_mod_2b_centrifuge_berth",
        "name": "B.A.S. v2 Mod 2B — PXL-F 'Pilgrim' Centrifuge & Full 3.75 m Helios 2 Terminal",
        "designation": "OOPS-BAS2-M2B",
        "subtitle": (
            f"Launch 5 (Kronos 1 <= 57 t) • {len(parts)} Parts • {dry_total:.2f} t Dry / {wet_total:.2f} t Wet "
            f"• 22 Crew (10 PXL-F 'Pilgrim' 18.03/20.04 m Ring + 6 PXL-2 'Shelter' + 6 PXL-3 'Asylum') "
            f"• Full 3.75 m FreeIva Entrance • 1,500 MP / 5,750 EC / 30 kNm • Helios 2 Berth @ World Z={world_berth_pos[2]:.2f} m"
        ),
        "program": "B.A.S. v2 (OOPS-BAS-02)",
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
            "world_mate_face_pos": list(WORLD_IF_HAB_FORE),
            "world_rot3d_deg": [90.0, 0.0, 0.0],
            "exposed_interfaces": [],
            "visiting_berths": [
                {
                    "berth_id": "BERTH-HELIOS-2",
                    "name": "Helios 2 Full 3.75 m Primary Docking Terminal",
                    "port_part": "dockingPort2",
                    "nodeType": "size1",
                    "local_pos": [0.0, round(y_berth_face, 4), 0.0],
                    "local_dir": [0.0, 1.0, 0.0],
                    "world_pos": world_berth_pos,
                    "world_dir": world_berth_dir,
                    "assigned_ship": "Helios 2 Mk4 SSTO (mk4nose-docking, 33.6 m long, 37.4 m span)",
                    "clearance_notes": (
                        f"Unobstructed full-3.75 m axial -Z berth at World Z={world_berth_pos[2]:.3f} m: "
                        f"nose stands {nose_to_ring_m:.2f} m ahead of Pilgrim's 20.04 m deployed ring; "
                        f"Helios 2 wings sit 28.1 m clear of Pilgrim and 61.9 m clear of Solar Truss with 360-deg roll freedom."
                    ),
                }
            ],
        },
        "dimensions": {
            "length_m": round(y_berth_face, 4),
            "standing_height_m": round(y_berth_face, 4),
            "core_diameter_m": 3.75,
            "stowed_diameter_m": 5.529,
            "deployed_centrifuge_diameter_m": 20.044,
            "deployed_centrifuge_ring_local_y_m": [ring_y_aft, ring_y_fore],
            "nose_to_ring_standoff_m": nose_to_ring_m,
            "helios2_berth_y_m": round(y_berth_face, 4),
            "com_y_wet_m": round(wy, 3),
            "com_lateral_offset_mm": lat_com_mm,
            "kronos1_lko_cap_t": 57.0,
            "crew_capacity_stowed": 12,
            "crew_capacity_deployed": 22,
            "soil_recycler_capacity": 22,
            "soil_capacity_units": 1100,
            "electric_charge_ec": 5750,
            "monopropellant_u": 1500,
            "reaction_wheel_knm": 30.0,
            "total_cost_funds": cost_total,
            "freeiva_passable": True,
        },
        "staging": [
            {
                "stage": 0,
                "name": "B.A.S. v2 Mod 2B — Pilgrim Centrifuge & Full 3.75 m Helios 2 Terminal (Kronos 1)",
                "engine": "4× RV-105x5 5-Way Aero RCS on PXL-3 'Asylum' + 30 kNm RC-XL001 RW",
                "propellant": "1,500 MP (6.00 t in PXL-3 'Asylum') • 5,750 EC • 0/1,100 Soil Buffer",
                "wet_mass_t": wet_total,
                "burnout_mass_t": dry_total,
                "dry_mass_t": dry_total,
                "vac_dv_ms": rcs_dv_ms,
                "kerbin_twr": 0.0,
                "crew_capacity_deployed": 22,
                "helios2_berth_local_y_m": round(y_berth_face, 4),
            }
        ],
        "views": {
            "side": {
                "title": "B.A.S. v2 MOD 2B — PXL-F 'PILGRIM' & FULL 3.75 m HELIOS 2 TERMINAL",
                "subtitle": (
                    f"{len(parts)} Parts • {dry_total:.2f} t Dry / {wet_total:.2f} t Wet (Kronos 1 <= 57 t) "
                    f"• {y_berth_face:.2f} m Tall × 20.04 m Deployed Ring • 22 Crew • 100% FreeIva • Berth @ World Z={world_berth_pos[2]:.2f} m"
                ),
                "y_min": -11.5,
                "y_max": 11.5,
                "z_min": -0.8,
                "z_max": 15.0,
            }
        },
        "checklist": [
            {
                "id": "m2b_core_stack",
                "title": "Assemble 8-Part Full 3.75 m FreeIva Spine (Grande -> Pilgrim -> Shelter -> Asylum -> Compact Nose)",
                "detail": (
                    "Set RC-XL001 (m2b_probe_rcxl001) as ROOT. Stack bottom-up from inverted Clamp-O-Tron 'Grande' "
                    "(mating face Y=0.000 m for IF-HAB-FORE): PXL-F 'Pilgrim' (stowed, 0/500 Soil) -> PXL-2 'Shelter' "
                    "(6 crew, White) -> PXL-3 'Asylum' (6 crew, B9 tankSwitch=MonoPropellant 1,500 MP) -> RC-XL001 (5,000 EC) -> "
                    "PXL-2A Conical (0.95 m) -> PPD-PAS Flat (0.27 m) -> Clamp-O-Tron size1 (mating face Y=13.745 m / World Z=-25.000 m)."
                ),
            },
            {
                "id": "m2b_freeiva_note",
                "title": "Zero FreeIva B9 Toggles Required (100% Native Passability)",
                "detail": (
                    "PXL-9 'Vista' has a bottom-only FreeIva hatch (placed as Mod 3A's Zenith Observatory Dome instead), "
                    "so Mod 2B uses PXL-2 'Shelter' + PXL-3 'Asylum' + RC-XL001 + PXL-2A + PPD-PAS Flat for a full 3.75 m "
                    "100% FreeIva-passable Helios 2 entrance with zero manual B9 passability toggles. Deploy Pilgrim after docking to open ring hatches."
                ),
            },
            {
                "id": "m2b_launch_and_dock",
                "title": "Kronos 1 Launch (28.14 t <= 57 t, 5.8 m Fairing Flare) & Post-Dock Pilgrim Deployment",
                "detail": (
                    "Verify 0.00 mm lateral CoM offset and keep PXL-F 'Pilgrim' STOWED (5.53 m envelope) inside Kronos 1's "
                    "5.0 m fairing (5.8 m flare). Hard-dock bottom Grande onto Mod 2A IF-HAB-FORE (World Z=-11.255 m), "
                    "enable Autostrut -> Grandparent, then deploy and spin up Pilgrim (+4.95 m clear ahead of Athena 3 ERV, 6.11 m behind Helios 2 berth)."
                ),
            },
        ],
        "parts": parts,
    }
    return bp


def main() -> int:
    bp = build_mod_2b()
    OUT_JSON.write_text(json.dumps(bp, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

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
        f"| world={berth['world_pos']} dir={berth['world_dir']} | nose_to_ring={dims['nose_to_ring_standoff_m']} m"
    )
    if errors:
        print("ERRORS:", errors)
        return 1
    print("verify_module_unlocked_and_meshes(): OK (0 locked parts, 0 fallbacks)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
