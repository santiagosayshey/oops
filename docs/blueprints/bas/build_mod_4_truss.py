#!/usr/bin/env python3
"""Generator and 3D geometric auditor for B.A.S. Mod 4P1/4S1 (Inboard Thermal/CMG/Battery)
and Mod 4P2/4S2 (Outboard 500 EC/s Solar) ISS Truss Wings (Helios 2 Mk4 Cargo Bay compatible).
"""
from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

BAS_DIR = Path(__file__).resolve().parent
BLUEPRINTS_DIR = BAS_DIR.parent
sys.path.insert(0, str(BAS_DIR))

from bas_math import (
    compose_pose,
    get_node_y,
    make_part_entry,
    verify_module_unlocked_and_meshes,
)
from tools.mu_parser import (
    PartConfigIndex,
    build_part_mesh,
    quat_rotate_vec,
    unity_euler_to_three_quat,
)

# Verified Helios 2 Mk4 Cargo Bay clear internal envelope (CRG-120 + CRG-240)
HELIOS2_BAY_LEN_M = 14.96
HELIOS2_BAY_WIDTH_M = 6.00
HELIOS2_BAY_HEIGHT_M = 3.80
HELIOS2_MAX_MASS_T = 40.0


def _part_world_bounds(
    part_name: str,
    pos3d: list[float],
    rot3d_deg: list[float],
    idx: PartConfigIndex,
) -> tuple[list[float], list[float]]:
    mesh = build_part_mesh(part_name, idx)
    bmin = mesh["bounds"]["min"]
    bmax = mesh["bounds"]["max"]
    q = tuple(unity_euler_to_three_quat(*rot3d_deg))
    corners = [
        (x, y, z)
        for x in (bmin[0], bmax[0])
        for y in (bmin[1], bmax[1])
        for z in (bmin[2], bmax[2])
    ]
    wpts = [quat_rotate_vec(q, c) for c in corners]
    wmin = [min(pos3d[i] + p[i] for p in wpts) for i in range(3)]
    wmax = [max(pos3d[i] + p[i] for p in wpts) for i in range(3)]
    return wmin, wmax


def _stack_next(
    idx: PartConfigIndex,
    y_cursor: float,
    part_name: str,
    inverted: bool = False,
) -> tuple[float, float]:
    """Place a vertical stack part starting at y_cursor; return (y_origin, y_top)."""
    sp = idx.resolve(part_name)
    assert sp is not None, f"Missing part {part_name}"
    y_top_node = get_node_y(sp, "top")
    y_bot_node = get_node_y(sp, "bottom")
    if not inverted:
        # bottom node sits at y_cursor -> y_orig + y_bot_node = y_cursor
        y_orig = y_cursor - y_bot_node
        y_top = y_orig + y_top_node
    else:
        # rotated 180 deg around Z: top node faces -Y at y_cursor, bottom node faces +Y
        # y_orig - y_top_node = y_cursor  -> y_orig = y_cursor + y_top_node
        # y_top = y_orig - y_bot_node
        y_orig = y_cursor + y_top_node
        y_top = y_orig - y_bot_node
    return round(y_orig, 5), round(y_top, 5)


def build_inboard_truss(idx: PartConfigIndex, side: str) -> dict[str, Any]:
    """Build Mod 4P1 (port) or Mod 4S1 (stbd) Inboard Thermal, CMG & Battery Truss."""
    is_port = side == "port"
    code = "4p1" if is_port else "4s1"
    pfx = "p1" if is_port else "s1"
    side_label = "Port" if is_port else "Starboard"
    wing_tag = "P1" if is_port else "S1"
    parent_if = "IF-PORT" if is_port else "IF-STBD"
    outboard_if = "IF-PORT-OUTBOARD" if is_port else "IF-STBD-OUTBOARD"
    world_rot = [0.0, 0.0, 90.0] if is_port else [0.0, 0.0, -90.0]
    beacon_color = "Red (R=1.0, G=0.0, B=0.0)" if is_port else "Green (R=0.0, G=1.0, B=0.0)"
    pos_x_world = "Zenith (+Y)" if is_port else "Nadir (-Y)"
    neg_x_world = "Nadir (-Y)" if is_port else "Zenith (+Y)"

    parts: list[dict[str, Any]] = []
    callout = 1

    def add(**kwargs: Any) -> dict[str, Any]:
        nonlocal callout
        entry = make_part_entry(idx, callout=callout, **kwargs)
        callout += 1
        parts.append(entry)
        return entry

    # --- Axial spine stack (+Y up = outboard; Y=0.0000 = bottom size2 mating face) ---
    y = 0.0

    # 1. Root mating docking port (inverted so node_stack_top sits at Y=0.0000 facing -Y)
    y_dock25, y = _stack_next(idx, y, "truss-octo-docking-25", inverted=True)
    add(
        pid=f"{pfx}_dock_inboard_25",
        part_name="truss-octo-docking-25",
        pos3d=[0.0, y_dock25, 0.0],
        rot3d_deg=[0.0, 0.0, 180.0],
        paw_tweaks=[
            f"Root mating port for {parent_if} (size2 Clamp-O-Tron Sr. mate)",
            "Autostrut: Grandparent",
            "Crossfeed: Enabled (transfers MP to station depot)",
        ],
        why=f"Inverted Octo-Girder Heavy Docking Connector mating flush onto Mod 1 Core {parent_if} at local Y=0.000 m.",
        fill_color="#94a3b8",
    )

    # 2. Octo-Girder Guidance Unit (25 kNm RW, 1,750 EC)
    y_drone, y = _stack_next(idx, y, "truss-octo-drone-01")
    add(
        pid=f"{pfx}_drone_core",
        part_name="truss-octo-drone-01",
        pos3d=[0.0, y_drone, 0.0],
        resources={"ElectricCharge": 1750.0},
        fuel_config="25 kNm Reaction Wheel • 1,750 EC • Full SAS Autonomy",
        paw_tweaks=["Control Point: Default (Forward +Y)", "Hibernation: Off during docking"],
        why="Autonomous guidance core for Helios 2 bay extraction and docking to Mod 1 Core; provides 25 kNm CMG authority.",
        fill_color="#64748b",
    )

    # 3. Octo->2.5m Adapter (flipped rot=[0,0,180] so octo top meets drone, round bottom faces +Y)
    y_adp1, y = _stack_next(idx, y, "truss-octo-adapter-01", inverted=True)
    add(
        pid=f"{pfx}_adapter_inboard",
        part_name="truss-octo-adapter-01",
        pos3d=[0.0, y_adp1, 0.0],
        rot3d_deg=[0.0, 0.0, 180.0],
        paw_tweaks=["Rigid Attachment: On"],
        why="Inverted Octo-Girder Adapter transitioning from octagonal guidance bus to 2.5 m CMG/battery/RCS equipment bus.",
        fill_color="#cbd5e1",
    )

    # 4. Large Reaction Wheel CMG (30 kNm -> 55 kNm total wing CMG)
    y_rw, y = _stack_next(idx, y, "asasmodule1-2")
    add(
        pid=f"{pfx}_cmg_rw",
        part_name="asasmodule1-2",
        pos3d=[0.0, y_rw, 0.0],
        fuel_config="30 kNm CMG Torque (55 kNm wing total with Octo Guidance)",
        paw_tweaks=["Torque Authority: 100% (Station Attitude Control)"],
        why="Heavy 2.5 m Control Moment Gyro providing propellant-free station attitude control.",
        fill_color="#475569",
    )

    # 5 & 6. Dual B-12K Rechargeable Battery Banks (24,000 EC -> 25,750 EC wing total)
    y_bat1, y = _stack_next(idx, y, "battery-25")
    add(
        pid=f"{pfx}_battery_1",
        part_name="battery-25",
        pos3d=[0.0, y_bat1, 0.0],
        resources={"ElectricCharge": 12000.0},
        fuel_config="12,000 EC Bank #1 (Kerbin Eclipse ZBO Cryo Reserve)",
        paw_tweaks=["Flow State: Enabled"],
        why="Primary 12,000 EC energy storage bank sustaining cryo ZBO chillers and station avionics through Kerbin night.",
        fill_color="#eab308",
    )

    y_bat2, y = _stack_next(idx, y, "battery-25")
    add(
        pid=f"{pfx}_battery_2",
        part_name="battery-25",
        pos3d=[0.0, y_bat2, 0.0],
        resources={"ElectricCharge": 12000.0},
        fuel_config="12,000 EC Bank #2 (25,750 EC wing total)",
        paw_tweaks=["Flow State: Enabled"],
        why="Redundant 12,000 EC energy storage bank guaranteeing >50% eclipse reserve margin across the full complex.",
        fill_color="#eab308",
    )

    # 7. FL-R750 RCS Fuel Tank (750 MP = 3.000 t propellant)
    y_rcs_tank, y = _stack_next(idx, y, "RCSTank1-2")
    add(
        pid=f"{pfx}_rcs_tank",
        part_name="RCSTank1-2",
        pos3d=[0.0, y_rcs_tank, 0.0],
        fuel_mass_t=3.0,
        resources={"MonoPropellant": 750.0},
        fuel_config="750 MP (3.000 t) — Docking & Station Reboost Reserve",
        paw_tweaks=["Full 750 MP at launch (fits Helios 2 40 t cap easily)"],
        why="2.5 m monopropellant tank powering autonomous truss docking and contributing 750 MP to station RCS reserves.",
        fill_color="#e2e8f0",
    )

    # 8. 2.5m->Octo Adapter (upright rot=[0,0,0] so round bottom meets RCSTank1-2, octo top meets truss)
    y_adp2, y = _stack_next(idx, y, "truss-octo-adapter-01")
    add(
        pid=f"{pfx}_adapter_outboard",
        part_name="truss-octo-adapter-01",
        pos3d=[0.0, y_adp2, 0.0],
        paw_tweaks=["Rigid Attachment: On"],
        why="Upright Octo-Girder Adapter transitioning from 2.5 m equipment bus back into the 7.50 m octagonal Thermal Bay.",
        fill_color="#cbd5e1",
    )

    # 9. 7.50 m Thermal Bay Truss (truss-octo-01)
    y_truss_bot = y
    y_truss, y = _stack_next(idx, y, "truss-octo-01")
    y_truss_top = y
    add(
        pid=f"{pfx}_thermal_truss",
        part_name="truss-octo-01",
        pos3d=[0.0, y_truss, 0.0],
        variant_name="Solid",
        fuel_config="Open Structural Octo-Girder (Solid structural variant, 0 fuel)",
        paw_tweaks=["B9PartSwitch: Solid (Dry Structural Girder)", "Autostrut: Grandparent"],
        why=f"7.50 m ISS-style {wing_tag} Thermal Radiator Bay supporting 1,500 kW of active thermal rejection on ±Z faces.",
        fill_color="#94a3b8",
    )

    # 10. Outboard Octagonal Docking Port (mates to Mod 4P2 / 4S2 Solar Truss)
    y_dock_out, y_tip_face = _stack_next(idx, y, "truss-octo-docking-octo")
    add(
        pid=f"{pfx}_dock_outboard_octo",
        part_name="truss-octo-docking-octo",
        pos3d=[0.0, y_dock_out, 0.0],
        paw_tweaks=[
            f"Exposes {outboard_if} (octo mate for Solar Truss)",
            "Autostrut: Grandparent",
            "Crossfeed: Enabled",
        ],
        why=f"Outboard Octo-Girder Docking Connector exposing {outboard_if} at local Y={y_tip_face:.4f} m for Solar Wing docking.",
        fill_color="#64748b",
    )

    # --- Active Thermal Radiators on ±Z faces of Thermal Bay (extend along world ±Z, orthogonal to ±Y solar!) ---
    # Truss flat faces are at exact X=±1.1875, Z=±1.1875.
    truss_flat = 1.1875

    # 2x foldingRadLarge (250 kW ea = 500 kW):
    # Three.js mesh: RadLrg_Base Z=[-0.191,-0.015], RadLRG_Host Z=[-0.015,+0.167], panels Z=[+0.129,+0.378], Y=[-3.478,+3.478].
    # KSP node_attach=[0,0,+0.1] (Unity LH) -> Three.js RH [0,0,-0.100].
    # On +Z face (rot=[0,0,0]): Z_orig = +1.1875 + 0.100 = +1.2875 -> Base bolts into wall [1.096..1.273], panels extend OUTWARD +Z [1.417..1.666]!
    # On -Z face (rot=[0,180,0]): Z_orig = -1.2875 -> Base bolts into wall [-1.273..-1.096], panels extend OUTWARD -Z [-1.666..-1.417]!
    # Placed at Y = 9.65 m -> Y span [6.172..13.128], strictly inside Thermal Bay [5.662..13.162], +17.8 cm clear of XR-500 below!
    y_rad_large = 9.65
    z_rad_large = round(truss_flat + 0.100, 5)
    for tag, z_sign, rot in (("aft_pz", +1.0, [0.0, 0.0, 0.0]), ("fore_nz", -1.0, [0.0, 180.0, 0.0])):
        z_dir_lbl = "Aft (+Z)" if z_sign > 0 else "Fore (-Z)"
        add(
            pid=f"{pfx}_rad_tcs_{tag}",
            part_name="foldingRadLarge",
            pos3d=[0.0, y_rad_large, z_sign * z_rad_large],
            rot3d_deg=rot,
            symmetry="2× (Symmetric ±Z Thermal Bay Faces)",
            fuel_config="250 kW Active Thermal Control System (Extends World " + z_dir_lbl + ")",
            paw_tweaks=["Stowed for Helios 2 bay transit (3.33 m total Z span); extend on orbit"],
            why=f"250 kW folding radiator mounted flush on {z_dir_lbl} truss wall, extending orthogonal to Zenith/Nadir solar arrays.",
            fill_color="#f8fafc",
        )

    # 2x radiator-universal-2 (XR-500, 500 kW ea = 1,000 kW):
    # Three.js mesh: Link mount X=[-0.109,+0.027], Y=[-0.075,+0.075]; folded panels X=[+0.163,+0.433], Y=[-1.278,+0.094], Z=[-0.619,+0.615].
    # On +Z face (rot=[0,90,0]): local +X -> +Z, local +Y -> +Y -> Link bolts into Z=+1.1875, panels sit at Z=[+1.351..+1.621] and unfold OUTWARD +Z!
    # On -Z face (rot=[0,-90,0]): local +X -> -Z, local +Y -> +Y -> Link bolts into Z=-1.1875, panels sit at Z=[-1.621..-1.351] and unfold OUTWARD -Z!
    # Mounted at Y = 5.90 m (Link at [5.825..5.975] bolted firmly on lower truss-octo-01 [5.662..13.162];
    # folded pack spans Y=[4.622..5.994] -> +17.8 cm clear of foldingRadLarge [6.172..13.128], +10.0 cm radially clear outside RCSTank1-2!).
    y_xr500 = 5.90
    for tag, z_sign, rot in (("aft_pz", +1.0, [0.0, 90.0, 0.0]), ("fore_nz", -1.0, [0.0, -90.0, 0.0])):
        z_dir_lbl = "Aft (+Z)" if z_sign > 0 else "Fore (-Z)"
        add(
            pid=f"{pfx}_rad_xr500_{tag}",
            part_name="radiator-universal-2",
            pos3d=[0.0, y_xr500, z_sign * truss_flat],
            rot3d_deg=rot,
            symmetry="2× (Symmetric ±Z Thermal Bay Faces)",
            fuel_config="500 kW XR-500 High-Temp Active Radiator (Extends World " + z_dir_lbl + ")",
            paw_tweaks=["Stowed for Helios 2 bay transit; extend on orbit for 1,500 kW wing rejection"],
            why=f"500 kW XR-500 radiator bolted to lower {z_dir_lbl} truss bay wall, clearing foldingRadLarge by 17.8 cm stowed and deployed.",
            fill_color="#cbd5e1",
        )

    # --- 4x RV-105x5 RCS Thruster Blocks on RCSTank1-2 (r=1.250 m, Y=4.25 m -> +17.9 cm below XR-500!) ---
    # Local mesh: X=[-0.114,+0.024], attach at X=0, thruster pod protrudes along local -X.
    y_rcs_blk = 4.25
    r_rcs = 1.250
    rcs_mounts = [
        ("px", [+r_rcs, y_rcs_blk, 0.0], [0.0, 180.0, 0.0], pos_x_world),
        ("nx", [-r_rcs, y_rcs_blk, 0.0], [0.0, 0.0, 0.0], neg_x_world),
        ("pz", [0.0, y_rcs_blk, +r_rcs], [0.0, -90.0, 0.0], "Aft (+Z)"),
        ("nz", [0.0, y_rcs_blk, -r_rcs], [0.0, 90.0, 0.0], "Fore (-Z)"),
    ]
    for tag, pos, rot, dir_lbl in rcs_mounts:
        add(
            pid=f"{pfx}_rcs_{tag}",
            part_name="rcsblock-aero-5way-1",
            pos3d=pos,
            rot3d_deg=rot,
            symmetry="4× (Cardinal Axes on FL-R750)",
            paw_tweaks=["Enable Fore/Aft/Translate & Attitude for autonomous truss docking"],
            why=f"5-way RCS quad on FL-R750 {dir_lbl} wall providing pure decoupled 6-DOF docking translation.",
            fill_color="#94a3b8",
        )

    # --- 2x Communotron 16-S Fixed Telemetry Antennas on ±X faces of Thermal Bay ---
    # Local mesh: Y=[-0.090,+0.068], X=[-0.593,+0.593] dipole, node_attach=[0,-0.05,0].
    # On +X (rot=[0,0,-90]): local +Y -> +X (outward), local X (dipole) -> -Y (sleek along truss axis!).
    # On -X (rot=[0,0,90]):  local +Y -> -X (outward), local X (dipole) -> +Y.
    y_ant = 6.50
    x_ant = round(truss_flat + 0.050, 5)
    for tag, x_sign, rot, dir_lbl in (
        ("px", +1.0, [0.0, 0.0, -90.0], pos_x_world),
        ("nx", -1.0, [0.0, 0.0, 90.0], neg_x_world),
    ):
        add(
            pid=f"{pfx}_ant_{tag}",
            part_name="SurfAntenna",
            pos3d=[x_sign * x_ant, y_ant, 0.0],
            rot3d_deg=rot,
            symmetry="2× (Symmetric ±X Truss Faces)",
            fuel_config="250k Direct Omni (Zero-Deploy Launch & Docking Telemetry)",
            paw_tweaks=["Always active (fixed aero-proof dipole)"],
            why=f"Fixed Communotron 16-S telemetry dipole flush along {dir_lbl} truss girder for continuous CommNet during docking.",
            fill_color="#e2e8f0",
        )

    # --- 2x Navigation Light Mk1 Beacons on ±X faces near outboard docking interface ---
    # Local mesh: backplate Z=-0.018, NavLightLens Z=[+0.014,+0.084] (points outward along local +Z).
    # On +X (rot=[0,-90,0]): local +Z -> +X (outward).
    # On -X (rot=[0,90,0]):  local +Z -> -X (outward).
    y_nav = 12.60
    for tag, x_sign, rot, dir_lbl in (
        ("px", +1.0, [0.0, -90.0, 0.0], pos_x_world),
        ("nx", -1.0, [0.0, 90.0, 0.0], neg_x_world),
    ):
        add(
            pid=f"{pfx}_nav_{tag}",
            part_name="navLight1",
            pos3d=[x_sign * truss_flat, y_nav, 0.0],
            rot3d_deg=rot,
            symmetry="2× (Outboard Docking Collar Beacons)",
            paw_tweaks=[f"Beacon Color: {beacon_color}", "Blink: 1.0 Hz"],
            why=f"{side_label} docking-collar navigation beacon ({beacon_color}) marking {outboard_if} during night rendezvous.",
            fill_color="#ef4444" if is_port else "#22c55e",
        )

    return _finalize_blueprint(
        idx=idx,
        bp_id=f"bas_mod_{code}_truss_{side}_inboard",
        name=f"B.A.S. Mod {code.upper()} — {side_label} Inboard Thermal, CMG & Battery Truss ({wing_tag})",
        designation=f"OOPS-BAS-{code.upper()}",
        subtitle_role=f"Helios 2 Cargo Bay Deliverable • 1,500 kW Active Radiators • 25,750 EC • 55 kNm CMG • 750 MP",
        parts=parts,
        docking_contract={
            "parent_interface": parent_if,
            "world_rot3d_deg": world_rot,
            "child_mate_port": "truss-octo-docking-25",
            "child_mate_node_type": "size2",
            "child_mate_local_pos": [0.0, 0.0, 0.0],
            "child_mate_local_dir": [0.0, -1.0, 0.0],
            "exposed_interfaces": {
                outboard_if: {
                    "port_part": "truss-octo-docking-octo",
                    "port_type": "octo",
                    "local_pos": [0.0, round(y_tip_face, 5), 0.0],
                    "local_dir": [0.0, 1.0, 0.0],
                }
            },
        },
        extra_dims={
            "solar_peak_ec_s": 0.0,
            "radiator_rejection_kw": 1500.0,
            "battery_ec": 25750,
            "reaction_wheel_knm": 55.0,
            "monopropellant_u": 750.0,
            "helios2_cargo_bay_fit": True,
        },
        staging_name=f"Helios 2 Mk4 Cargo Bay Payload — {side_label} {wing_tag} Inboard Thermal/CMG Truss",
        staging_desc="Autonomous RCS extraction from Helios 2 bay -> dock size2 root port to Mod 1 Core " + parent_if,
        checklist=[
            f"STOWED CARGO CHECK: Verify all 4 radiators (2x TCS-Large + 2x XR-500) are stowed; envelope fits Helios 2 Mk4 bay (<= 14.96 x 6.00 x 3.80 m).",
            f"BAY EXTRACTION & DOCK: Undock payload cradle inside 200x200 km orbit, translate clear via 4x RV-105x5 quads, and dock size2 root port onto Mod 1 Core {parent_if} with radiators aligned Fore/Aft (±Z).",
            f"THERMAL ACTIVATION: Extend 2x foldingRadLarge (500 kW) and 2x XR-500 (1,000 kW) along world ±Z (1,500 kW wing rejection, orthogonal to Zenith/Nadir solar planes).",
            f"OUTBOARD HANDOFF: Verify {outboard_if} octagonal tip port is clear and unblocked for Mod {code[:2]}2 Solar Truss delivery.",
        ],
    )


def build_solar_truss(idx: PartConfigIndex, side: str) -> dict[str, Any]:
    """Build Mod 4P2 (port) or Mod 4S2 (stbd) Outboard 500 EC/s Solar Array Truss."""
    is_port = side == "port"
    code = "4p2" if is_port else "4s2"
    pfx = "p2" if is_port else "s2"
    side_label = "Port" if is_port else "Starboard"
    wing_tag = "P4" if is_port else "S4"
    parent_if = "IF-PORT-OUTBOARD" if is_port else "IF-STBD-OUTBOARD"
    tip_if = "IF-PORT-TIP" if is_port else "IF-STBD-TIP"
    world_rot = [0.0, 0.0, 90.0] if is_port else [0.0, 0.0, -90.0]
    beacon_color = "Red (R=1.0, G=0.0, B=0.0)" if is_port else "Green (R=0.0, G=1.0, B=0.0)"
    pos_x_world = "Zenith (+Y)" if is_port else "Nadir (-Y)"
    neg_x_world = "Nadir (-Y)" if is_port else "Zenith (+Y)"

    parts: list[dict[str, Any]] = []
    callout = 1

    def add(**kwargs: Any) -> dict[str, Any]:
        nonlocal callout
        entry = make_part_entry(idx, callout=callout, **kwargs)
        callout += 1
        parts.append(entry)
        return entry

    # --- Axial spine stack (+Y up = outboard; Y=0.0000 = inverted octo docking port mating face) ---
    y = 0.0

    # 1. Root mating octagonal docking port (inverted so node_stack_top sits at Y=0.0000 facing -Y)
    y_dock_in, y = _stack_next(idx, y, "truss-octo-docking-octo", inverted=True)
    add(
        pid=f"{pfx}_dock_inboard_octo",
        part_name="truss-octo-docking-octo",
        pos3d=[0.0, y_dock_in, 0.0],
        rot3d_deg=[0.0, 0.0, 180.0],
        paw_tweaks=[
            f"Root mating port for {parent_if} (octo mate to Mod {code[:2]}1 Inboard Truss)",
            "Autostrut: Grandparent",
            "Crossfeed: Enabled",
        ],
        why=f"Inverted Octo-Girder Docking Connector mating flush onto {parent_if} at local Y=0.000 m.",
        fill_color="#64748b",
    )

    # 2. SARJ Rotary Joint Hub (truss-octo-hub-01, ±1.27087 m)
    y_hub, y = _stack_next(idx, y, "truss-octo-hub-01")
    add(
        pid=f"{pfx}_sarj_hub",
        part_name="truss-octo-hub-01",
        pos3d=[0.0, y_hub, 0.0],
        paw_tweaks=["Rigid Attachment: On", "Autostrut: Grandparent"],
        why="ISS-style Solar Alpha Rotary Joint (SARJ) structural hub anchoring the inboard OKEB-45 solar blanket pair.",
        fill_color="#94a3b8",
    )

    # 3. 7.50 m Outboard Solar Bay Truss (truss-octo-01)
    y_truss, y = _stack_next(idx, y, "truss-octo-01")
    add(
        pid=f"{pfx}_solar_truss",
        part_name="truss-octo-01",
        pos3d=[0.0, y_truss, 0.0],
        variant_name="Solid",
        fuel_config="Open Structural Octo-Girder (Solid structural variant, 0 fuel)",
        paw_tweaks=["B9PartSwitch: Solid (Dry Structural Girder)", "Autostrut: Grandparent"],
        why=f"7.50 m {wing_tag} Outboard Solar Bay providing 6.89 m clean axial separation between inner and outer OKEB-45 pairs.",
        fill_color="#94a3b8",
    )

    # 4. Self-docking Octo-Girder Guidance Core (25 kNm RW, 1,750 EC)
    y_drone, y = _stack_next(idx, y, "truss-octo-drone-01")
    add(
        pid=f"{pfx}_drone_core",
        part_name="truss-octo-drone-01",
        pos3d=[0.0, y_drone, 0.0],
        resources={"ElectricCharge": 1750.0},
        fuel_config="25 kNm Reaction Wheel • 1,750 EC • Self-Docking Tug Core",
        paw_tweaks=["Control Point: Reversed (-Y) during root docking onto " + parent_if],
        why="Autonomous self-docking guidance core for Helios 2 bay extraction and alignment onto " + parent_if + ".",
        fill_color="#64748b",
    )

    # 5. Tip Expansion Octagonal Docking Cap
    y_dock_tip, y_tip_face = _stack_next(idx, y, "truss-octo-docking-octo")
    add(
        pid=f"{pfx}_dock_tip_octo",
        part_name="truss-octo-docking-octo",
        pos3d=[0.0, y_dock_tip, 0.0],
        paw_tweaks=[f"Exposes future tip expansion port {tip_if} (octo)"],
        why=f"Outboard octagonal expansion cap exposing {tip_if} at local Y={y_tip_face:.4f} m for future power upgrades.",
        fill_color="#64748b",
    )

    # --- 4x OKEB-45 'Nautilus' Blanket Photovoltaic Arrays (125 EC/s ea = 500 EC/s per wing!) ---
    # Local mesh: X=[-1.5554,-0.0044] (extends OUTWARD along local -X!), Y=[-1.8888,+0.2642], Z=[-0.2694,+0.2686].
    # node_attach=[-0.021, 0, 0] dir=[+1, 0, 0].
    # Rotate 180 deg around deploy axis so folded canisters tuck OUTWARD (+Y) instead of overhanging behind Y=0 docking port!
    # - On +X face: rot=[0, 0, 180] -> +X->-X (so local -X extends OUTWARD +X!), +Y->-Y (canister Y=[-0.264,+1.889] outboard!), +Z->+Z!
    #   node_attach (-0.021,0,0) rotates to (+0.021,0,0), so X_orig = +X_wall - 0.021!
    # - On -X face: rot=[180, 0, 0] -> +X->+X (so local -X extends OUTWARD -X!), +Y->-Y (canister Y=[-0.264,+1.889] outboard!), +Z->-Z!
    #   node_attach (-0.021,0,0) stays (-0.021,0,0), so X_orig = -X_wall + 0.021!
    hub_flat = 1.27087
    truss_flat = 1.1875

    solar_mounts = [
        ("inner_px", +1.0, hub_flat, y_hub, [0.0, 0.0, 180.0], pos_x_world, "Inboard SARJ Hub"),
        ("inner_nx", -1.0, hub_flat, y_hub, [180.0, 0.0, 0.0], neg_x_world, "Inboard SARJ Hub"),
        ("outer_px", +1.0, truss_flat, 8.35, [0.0, 0.0, 180.0], pos_x_world, "Outboard Solar Bay"),
        ("outer_nx", -1.0, truss_flat, 8.35, [180.0, 0.0, 0.0], neg_x_world, "Outboard Solar Bay"),
    ]
    for tag, x_sign, x_wall, y_pos, rot, dir_lbl, bay_lbl in solar_mounts:
        x_orig = round(x_sign * (x_wall - 0.021), 5)
        add(
            pid=f"{pfx}_solar_{tag}",
            part_name="nfs-panel-deploying-blanket-nautilus-1",
            pos3d=[x_orig, round(y_pos, 5), 0.0],
            rot3d_deg=rot,
            symmetry="4× (2 Inner SARJ + 2 Outer Bay, 6.89 m Pitch)",
            fuel_config=f"125 EC/s Sun-Tracking Blanket Array (Extends World {dir_lbl})",
            paw_tweaks=[
                "NON-RETRACTABLE: Keep STOWED inside Helios 2 Mk4 Cargo Bay (5.61 m total X span <= 6.00 m doors)!",
                f"Deploy ONLY after docking onto {parent_if}!",
            ],
            why=f"125 EC/s OKEB-45 'Nautilus' array on {bay_lbl} extending World {dir_lbl}; 6.89 m pitch gives >1.4 m deployed clearance.",
            fill_color="#f59e0b",
        )

    # --- 2x FL-R20 (rcsTankMini) Monopropellant Tanks (20 MP ea = 40 MP total, ~100 m/s RCS dV) ---
    # Mounted on ±X faces at Y=4.90 m (dead center of the 4.74 m gap between inner & outer solar canisters;
    # keeps Z height at a razor-slim 2.60 m inside Helios 2 Mk4 bay and clears deployed blankets by >1.0 m!).
    # node_attach=[0.25, 0, 0] dir=[1, 0, 0] -> on +X face want local +X -> -X (into wall): rot=[0, 180, 0], X_orig = +1.1875 + 0.25 = +1.4375.
    # On -X face want local +X -> +X (into wall): rot=[0, 0, 0], X_orig = -1.1875 - 0.25 = -1.4375.
    y_mp = 4.90
    x_mp = round(truss_flat + 0.25, 5)
    for tag, x_sign, rot, dir_lbl in (
        ("px", +1.0, [0.0, 180.0, 0.0], pos_x_world),
        ("nx", -1.0, [0.0, 0.0, 0.0], neg_x_world),
    ):
        add(
            pid=f"{pfx}_mp_tank_{tag}",
            part_name="rcsTankMini",
            pos3d=[x_sign * x_mp, y_mp, 0.0],
            rot3d_deg=rot,
            symmetry="2× (Symmetric ±X Mid-Bay)",
            fuel_mass_t=0.08,
            resources={"MonoPropellant": 20.0},
            fuel_config="20 MP (0.080 t) — 40 MP Total (~100 m/s Self-Docking RCS dV)",
            paw_tweaks=["Full 20 MP at launch for autonomous docking to " + parent_if],
            why=f"Compact FL-R20 tank tucked on {dir_lbl} mid-truss face inside solar envelope, preserving 2.60 m Helios 2 bay height.",
            fill_color="#e2e8f0",
        )

    # --- 4x RV-105x5 RCS Thruster Blocks at exact CoM plane (Y=5.66 m) on ±X/±Z faces ---
    # Local mesh: X=[-0.114,+0.024], thruster pod protrudes along local -X.
    y_rcs = 5.66
    rcs_mounts = [
        ("px", [+truss_flat, y_rcs, 0.0], [0.0, 180.0, 0.0], pos_x_world),
        ("nx", [-truss_flat, y_rcs, 0.0], [0.0, 0.0, 0.0], neg_x_world),
        ("pz", [0.0, y_rcs, +truss_flat], [0.0, -90.0, 0.0], "Aft (+Z)"),
        ("nz", [0.0, y_rcs, -truss_flat], [0.0, 90.0, 0.0], "Fore (-Z)"),
    ]
    for tag, pos, rot, dir_lbl in rcs_mounts:
        add(
            pid=f"{pfx}_rcs_{tag}",
            part_name="rcsblock-aero-5way-1",
            pos3d=pos,
            rot3d_deg=rot,
            symmetry="4× (CoM Plane Cardinal Quads)",
            paw_tweaks=["Mounted at wet CoM (Y=5.66 m) for zero-torque docking translation"],
            why=f"5-way RCS quad at module CoM on {dir_lbl} truss wall for clean autonomous docking onto {parent_if}.",
            fill_color="#94a3b8",
        )

    # --- 2x Navigation Light Mk1 Tip Beacons on ±Z faces near wingtip ---
    # Local mesh: backplate Z=-0.018, NavLightLens Z=[+0.014,+0.084] (points outward along local +Z).
    # On +Z face: rot=[0,0,0] -> +Z outward! On -Z face: rot=[0,180,0] -> -Z outward!
    y_nav = 9.95
    for tag, z_sign, rot, dir_lbl in (
        ("aft_pz", +1.0, [0.0, 0.0, 0.0], "Aft (+Z)"),
        ("fore_nz", -1.0, [0.0, 180.0, 0.0], "Fore (-Z)"),
    ):
        add(
            pid=f"{pfx}_nav_{tag}",
            part_name="navLight1",
            pos3d=[0.0, y_nav, z_sign * truss_flat],
            rot3d_deg=rot,
            symmetry="2× (Wingtip Fore/Aft Beacons)",
            paw_tweaks=[f"Beacon Color: {beacon_color}", "Blink: 0.5 Hz"],
            why=f"{side_label} wingtip navigation beacon ({beacon_color}) marking outer station boundary along {dir_lbl}.",
            fill_color="#ef4444" if is_port else "#22c55e",
        )

    return _finalize_blueprint(
        idx=idx,
        bp_id=f"bas_mod_{code}_truss_{side}_solar",
        name=f"B.A.S. Mod {code.upper()} — {side_label} Outboard 500 EC/s Solar Truss ({wing_tag})",
        designation=f"OOPS-BAS-{code.upper()}",
        subtitle_role=f"Helios 2 Cargo Bay Deliverable • 4x OKEB-45 'Nautilus' (500 EC/s) • SARJ Hub • Self-Docking Tug",
        parts=parts,
        docking_contract={
            "parent_interface": parent_if,
            "world_rot3d_deg": world_rot,
            "child_mate_port": "truss-octo-docking-octo",
            "child_mate_node_type": "octo",
            "child_mate_local_pos": [0.0, 0.0, 0.0],
            "child_mate_local_dir": [0.0, -1.0, 0.0],
            "exposed_interfaces": {
                tip_if: {
                    "port_part": "truss-octo-docking-octo",
                    "port_type": "octo",
                    "local_pos": [0.0, round(y_tip_face, 5), 0.0],
                    "local_dir": [0.0, 1.0, 0.0],
                }
            },
        },
        extra_dims={
            "solar_peak_ec_s": 500.0,
            "radiator_rejection_kw": 0.0,
            "battery_ec": 1750,
            "reaction_wheel_knm": 25.0,
            "monopropellant_u": 40.0,
            "solar_pair_pitch_m": round(8.35 - y_hub, 3),
            "helios2_cargo_bay_fit": True,
        },
        staging_name=f"Helios 2 Mk4 Cargo Bay Payload — {side_label} {wing_tag} Outboard 500 EC/s Solar Truss",
        staging_desc="Autonomous RCS extraction from Helios 2 bay -> dock octo root port onto " + parent_if,
        checklist=[
            f"STOWED CARGO CHECK: Confirm all 4x OKEB-45 'Nautilus' arrays are STOWED (non-retractable!); stowed box <= 10.96 x 5.61 x 2.60 m fits Helios 2 Mk4 bay cleanly.",
            f"BAY EXTRACTION & DOCK: Release payload cradle in 200x200 km orbit, control from Octo Guidance (reversed), and dock onto {parent_if} with solar wings aligned Zenith/Nadir (±Y world).",
            "SOLAR DEPLOYMENT: After hard dock & autostrut lock, extend all 4x OKEB-45 'Nautilus' blanket arrays (500 EC/s wing output, 1,000 EC/s station total).",
        ],
    )


def _finalize_blueprint(
    *,
    idx: PartConfigIndex,
    bp_id: str,
    name: str,
    designation: str,
    subtitle_role: str,
    parts: list[dict[str, Any]],
    docking_contract: dict[str, Any],
    extra_dims: dict[str, Any],
    staging_name: str,
    staging_desc: str,
    checklist: list[str],
) -> dict[str, Any]:
    gmin = [1e9, 1e9, 1e9]
    gmax = [-1e9, -1e9, -1e9]
    dry_t = 0.0
    fuel_t = 0.0
    cost = 0
    for p in parts:
        wmin, wmax = _part_world_bounds(p["part_name"], p["pos3d"], p["rot3d_deg"], idx)
        for i in range(3):
            gmin[i] = min(gmin[i], wmin[i])
            gmax[i] = max(gmax[i], wmax[i])
        dry_t += float(p["dry_mass_t"])
        fuel_t += float(p["fuel_mass_t"])
        cost += int(p["cost"])

    span_x = round(gmax[0] - gmin[0], 3)
    span_y = round(gmax[1] - gmin[1], 3)
    span_z = round(gmax[2] - gmin[2], 3)
    wet_t = round(dry_t + fuel_t, 3)
    dry_t = round(dry_t, 3)

    dims = {
        "length_m": span_y,
        "standing_height_m": span_y,
        "stowed_width_x_m": span_x,
        "stowed_depth_z_m": span_z,
        "core_diameter_m": 2.5,
        "dry_mass_t": dry_t,
        "wet_mass_t": wet_t,
        "helios2_bay_cap_t": HELIOS2_MAX_MASS_T,
        **extra_dims,
    }

    subtitle = (
        f"{len(parts)} Parts • {dry_t:.2f} t Dry / {wet_t:.2f} t Wet (Helios 2 <= 40 t) • "
        f"Stowed {span_y:.2f}m L × {max(span_x, span_z):.2f}m W × {min(span_x, span_z):.2f}m H • "
        f"{subtitle_role}"
    )

    return {
        "schema_version": 1,
        "mode": "vab",
        "id": bp_id,
        "name": name,
        "designation": designation,
        "subtitle": subtitle,
        "program": "B.A.S.",
        "facility": "VAB",
        "gravity_ms2": 9.80665,
        "docking_contract": docking_contract,
        "dimensions": dims,
        "staging": [
            {
                "stage": 0,
                "name": staging_name,
                "engine": "4x RV-105x5 5-Way RCS Quads (Autonomous Docking)",
                "propellant": staging_desc,
                "wet_mass_t": wet_t,
                "burnout_mass_t": dry_t,
                "dry_mass_t": dry_t,
                "vac_dv_ms": 0,
            }
        ],
        "views": {
            "side": {
                "title": name.upper(),
                "subtitle": subtitle,
                "y_min": round(min(gmin[0], gmin[2]) - 0.8, 2),
                "y_max": round(max(gmax[0], gmax[2]) + 0.8, 2),
                "z_min": round(gmin[1] - 0.5, 2),
                "z_max": round(gmax[1] + 0.8, 2),
            }
        },
        "checklist": checklist,
        "parts": parts,
    }


def audit_module(bp: dict[str, Any], path: Path, idx: PartConfigIndex) -> list[str]:
    """Strict 3D geometry, orientation, bay-fit, docking-port, and overlap audit."""
    errs: list[str] = []
    parts = bp["parts"]
    dc = bp["docking_contract"]

    # 1. Verify unlocked + 0 fallback meshes
    cnt, v_errs = verify_module_unlocked_and_meshes(path)
    errs.extend(v_errs)

    # 2. Verify count == 1 for all parts
    for p in parts:
        if p.get("count") != 1:
            errs.append(f"{bp['id']}:{p['id']} count={p.get('count')} != 1")

    # 3. Verify root mating port face at exact (0,0,0) facing (0,-1,0)
    root = parts[0]
    sp_root = idx.resolve(root["part_name"])
    assert sp_root is not None
    top_node = sp_root["nodes"]["node_stack_top"]["pos"]
    q_root = tuple(unity_euler_to_three_quat(*root["rot3d_deg"]))
    r_face = [root["pos3d"][i] + quat_rotate_vec(q_root, tuple(top_node))[i] for i in range(3)]
    r_dir = quat_rotate_vec(q_root, (0.0, 1.0, 0.0))
    if math.dist(r_face, (0.0, 0.0, 0.0)) > 1e-4:
        errs.append(f"{bp['id']}: root port face {r_face} != (0,0,0)")
    if math.dist(r_dir, (0.0, -1.0, 0.0)) > 1e-4:
        errs.append(f"{bp['id']}: root port dir {r_dir} != (0,-1,0)")

    # 4. Verify exposed outboard/tip port matches docking_contract
    for if_id, info in dc.get("exposed_interfaces", {}).items():
        tip_matches = [
            p for p in parts[1:] if p["part_name"] == info["port_part"]
        ]
        if not tip_matches:
            errs.append(f"{bp['id']}: exposed {if_id} missing part {info['port_part']}")
        else:
            tp = tip_matches[-1]
            sp_t = idx.resolve(tp["part_name"])
            assert sp_t is not None
            qt = tuple(unity_euler_to_three_quat(*tp["rot3d_deg"]))
            t_face = [tp["pos3d"][i] + quat_rotate_vec(qt, tuple(sp_t["nodes"]["node_stack_top"]["pos"]))[i] for i in range(3)]
            t_dir = quat_rotate_vec(qt, (0.0, 1.0, 0.0))
            if math.dist(t_face, info["local_pos"]) > 1e-4:
                errs.append(f"{bp['id']}: {if_id} face {t_face} != {info['local_pos']}")
            if math.dist(t_dir, info["local_dir"]) > 1e-4:
                errs.append(f"{bp['id']}: {if_id} dir {t_dir} != {info['local_dir']}")

    # 5. Verify Helios 2 Cargo Bay envelope fit
    dims = bp["dimensions"]
    length = dims["length_m"]
    w_lat = max(dims["stowed_width_x_m"], dims["stowed_depth_z_m"])
    h_lat = min(dims["stowed_width_x_m"], dims["stowed_depth_z_m"])
    if length > HELIOS2_BAY_LEN_M:
        errs.append(f"{bp['id']}: length {length}m > Helios 2 bay {HELIOS2_BAY_LEN_M}m")
    if w_lat > HELIOS2_BAY_WIDTH_M:
        errs.append(f"{bp['id']}: max width {w_lat}m > Helios 2 bay {HELIOS2_BAY_WIDTH_M}m")
    if h_lat > HELIOS2_BAY_HEIGHT_M:
        errs.append(f"{bp['id']}: min height {h_lat}m > Helios 2 bay {HELIOS2_BAY_HEIGHT_M}m")
    if dims["wet_mass_t"] > HELIOS2_MAX_MASS_T:
        errs.append(f"{bp['id']}: wet mass {dims['wet_mass_t']}t > {HELIOS2_MAX_MASS_T}t")

    # 6. Verify every radiator, solar wing, RCS, antenna, tank, beacon sits OUTSIDE truss wall & extends OUTWARD
    wrot = dc["world_rot3d_deg"]
    qw_mod = tuple(unity_euler_to_three_quat(*wrot))
    surf_boxes: list[tuple[str, str, list[float], list[float]]] = []
    for p in parts:
        pn = p["part_name"]
        bmin, bmax = _part_world_bounds(pn, p["pos3d"], p["rot3d_deg"], idx)
        if pn in (
            "foldingRadLarge",
            "radiator-universal-2",
            "nfs-panel-deploying-blanket-nautilus-1",
            "rcsblock-aero-5way-1",
            "rcsTankMini",
            "SurfAntenna",
            "navLight1",
        ):
            surf_boxes.append((p["id"], pn, bmin, bmax))
            q = tuple(unity_euler_to_three_quat(*p["rot3d_deg"]))
            if pn == "foldingRadLarge":
                # Panels extend along local +Z
                ext_local = quat_rotate_vec(q, (0.0, 0.0, 1.0))
                ext_world = quat_rotate_vec(qw_mod, ext_local)
                want_sign = 1.0 if p["pos3d"][2] > 0 else -1.0
                if abs(ext_local[2] - want_sign) > 1e-4 or abs(ext_world[2] - want_sign) > 1e-4:
                    errs.append(f"{p['id']}: foldingRadLarge extends local={ext_local} world={ext_world}, want ±Z={want_sign}")
                # Verify panel pack sits outside Z=±1.1875 (not buried inside truss!)
                if want_sign > 0 and bmax[2] < 1.50:
                    errs.append(f"{p['id']}: foldingRadLarge buried inside truss! Zmax={bmax[2]:.3f}")
                if want_sign < 0 and bmin[2] > -1.50:
                    errs.append(f"{p['id']}: foldingRadLarge buried inside truss! Zmin={bmin[2]:.3f}")
            elif pn == "radiator-universal-2":
                # Panels extend along local +X
                ext_local = quat_rotate_vec(q, (1.0, 0.0, 0.0))
                ext_world = quat_rotate_vec(qw_mod, ext_local)
                want_sign = 1.0 if p["pos3d"][2] > 0 else -1.0
                if abs(ext_local[2] - want_sign) > 1e-4 or abs(ext_world[2] - want_sign) > 1e-4:
                    errs.append(f"{p['id']}: XR-500 extends local={ext_local} world={ext_world}, want ±Z={want_sign}")
                if want_sign > 0 and bmax[2] < 1.50:
                    errs.append(f"{p['id']}: XR-500 buried inside truss! Zmax={bmax[2]:.3f}")
                if want_sign < 0 and bmin[2] > -1.50:
                    errs.append(f"{p['id']}: XR-500 buried inside truss! Zmin={bmin[2]:.3f}")
            elif pn == "nfs-panel-deploying-blanket-nautilus-1":
                # Solar blanket extends along local -X!
                ext_local = quat_rotate_vec(q, (-1.0, 0.0, 0.0))
                ext_world = quat_rotate_vec(qw_mod, ext_local)
                want_sign = 1.0 if p["pos3d"][0] > 0 else -1.0
                if abs(ext_local[0] - want_sign) > 1e-4:
                    errs.append(f"{p['id']}: OKEB-45 extends local={ext_local}, want X={want_sign}")
                if abs(abs(ext_world[1]) - 1.0) > 1e-4:
                    errs.append(f"{p['id']}: OKEB-45 world dir={ext_world}, expected Zenith/Nadir ±Y!")
                if want_sign > 0 and (bmin[0] < 1.15 or bmax[0] < 2.60):
                    errs.append(f"{p['id']}: OKEB-45 +X bounds wrong: [{bmin[0]:.3f}, {bmax[0]:.3f}]")
                if want_sign < 0 and (bmax[0] > -1.15 or bmin[0] > -2.60):
                    errs.append(f"{p['id']}: OKEB-45 -X bounds wrong: [{bmin[0]:.3f}, {bmax[0]:.3f}]")
                if bmin[1] < 0.05:
                    errs.append(f"{p['id']}: OKEB-45 overhangs past Y=0 docking face! Ymin={bmin[1]:.3f}")
            elif pn == "rcsblock-aero-5way-1":
                # Pod protrudes along local -X
                out_dir = quat_rotate_vec(q, (-1.0, 0.0, 0.0))
                r_vec = (p["pos3d"][0], 0.0, p["pos3d"][2])
                rn = math.hypot(r_vec[0], r_vec[2])
                dot = (out_dir[0] * r_vec[0] + out_dir[2] * r_vec[2]) / rn
                if dot < 0.999:
                    errs.append(f"{p['id']}: RCS pod faces inward! dot={dot:.3f}")
            elif pn == "SurfAntenna":
                # Dipole protrudes along local +Y
                out_dir = quat_rotate_vec(q, (0.0, 1.0, 0.0))
                want_sign = 1.0 if p["pos3d"][0] > 0 else -1.0
                if abs(out_dir[0] - want_sign) > 1e-4:
                    errs.append(f"{p['id']}: SurfAntenna faces wrong way! out={out_dir}")
            elif pn == "navLight1":
                # Lens protrudes along local +Z
                out_dir = quat_rotate_vec(q, (0.0, 0.0, 1.0))
                r_vec = (p["pos3d"][0], 0.0, p["pos3d"][2])
                rn = math.hypot(r_vec[0], r_vec[2])
                dot = (out_dir[0] * r_vec[0] + out_dir[2] * r_vec[2]) / rn
                if dot < 0.999:
                    errs.append(f"{p['id']}: navLight1 lens faces inward! dot={dot:.3f}")

    # 7. Check ZERO overlap among surface-mounted parts
    for i in range(len(surf_boxes)):
        id1, _, a1, b1 = surf_boxes[i]
        for j in range(i + 1, len(surf_boxes)):
            id2, _, a2, b2 = surf_boxes[j]
            ox = min(b1[0], b2[0]) - max(a1[0], a2[0])
            oy = min(b1[1], b2[1]) - max(a1[1], a2[1])
            oz = min(b1[2], b2[2]) - max(a1[2], a2[2])
            if ox > 0.005 and oy > 0.005 and oz > 0.005:
                errs.append(f"{bp['id']}: SURFACE OVERLAP {id1} vs {id2}: dx={ox:.3f} dy={oy:.3f} dz={oz:.3f}")

    return errs


def main() -> int:
    idx = PartConfigIndex.load()
    targets = [
        ("mod_4p1_truss_port_inboard.json", build_inboard_truss(idx, "port")),
        ("mod_4s1_truss_stbd_inboard.json", build_inboard_truss(idx, "stbd")),
        ("mod_4p2_truss_port_solar.json", build_solar_truss(idx, "port")),
        ("mod_4s2_truss_stbd_solar.json", build_solar_truss(idx, "stbd")),
    ]

    all_errors: list[str] = []
    for fname, bp in targets:
        out_path = BAS_DIR / fname
        out_path.write_text(json.dumps(bp, indent=2) + "\n", encoding="utf-8")

        # Create/refresh symlink docs/blueprints/bas_<fname> -> bas/<fname>
        sym_path = BLUEPRINTS_DIR / f"bas_{fname}"
        rel_target = Path("bas") / fname
        if sym_path.is_symlink() or sym_path.exists():
            sym_path.unlink()
        os.symlink(rel_target, sym_path)

        errs = audit_module(bp, out_path, idx)
        all_errors.extend(errs)
        d = bp["dimensions"]
        # Compute wet CoM Y for telemetry summary
        com_y = sum((p["dry_mass_t"] + p["fuel_mass_t"]) * p["pos3d"][1] for p in bp["parts"]) / d["wet_mass_t"]
        status = "OK" if not errs else f"FAIL({len(errs)})"
        print(
            f"[{status}] {bp['id']:34s} | parts={len(bp['parts']):2d} | "
            f"mass={d['dry_mass_t']:.3f}/{d['wet_mass_t']:.3f}t | "
            f"box={d['length_m']:.2f}L x {d['stowed_width_x_m']:.2f}X x {d['stowed_depth_z_m']:.2f}Z m | "
            f"CoM_Y={com_y:.2f}m | EC/s={d['solar_peak_ec_s']:.0f} | Rad={d['radiator_rejection_kw']:.0f}kW"
        )
        for e in errs:
            print(f"   [ERR] {e}")

    # Verify rigid-body mating & zero inter-module overlap across (m1 -> m4p1 -> m4p2) & (m1 -> m4s1 -> m4s2)
    m1_path = BAS_DIR / "mod_1_core.json"
    if m1_path.is_file():
        m1 = json.loads(m1_path.read_text(encoding="utf-8"))
        # Place m1 at (0,0,-4.281) rot=[-90,0,0]
        pxl_t1 = [p for p in m1["parts"] if p["part_name"] == "sspx-tube-375-1"]
        m1_pos = (0.0, 0.0, -round(float(pxl_t1[0]["pos3d"][1]), 5))
        m1_rot = [-90.0, 0.0, 0.0]

        def _world_parts(bp_data: dict[str, Any], wpos: tuple[float, float, float], wrot: list[float]) -> list[tuple[str, str, list[float], list[float]]]:
            out = []
            for p in bp_data["parts"]:
                pw, rw = compose_pose(wpos, wrot, tuple(p["pos3d"]), list(p.get("rot3d_deg", [0, 0, 0])))
                wmin, wmax = _part_world_bounds(p["part_name"], pw, rw, idx)
                out.append((p["id"], p["part_name"], wmin, wmax))
            return out

        def _if_world(bp_data: dict[str, Any], wpos: tuple[float, float, float], wrot: list[float], if_id: str) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
            info = bp_data["docking_contract"]["exposed_interfaces"][if_id]
            q = tuple(unity_euler_to_three_quat(*wrot))
            dp = quat_rotate_vec(q, tuple(info["local_pos"]))
            wd = quat_rotate_vec(q, tuple(info["local_dir"]))
            return (wpos[0] + dp[0], wpos[1] + dp[1], wpos[2] + dp[2]), wd

        bp_map = {fname: bp for fname, bp in targets}
        p_in_pos, _ = _if_world(m1, m1_pos, m1_rot, "IF-PORT")
        s_in_pos, _ = _if_world(m1, m1_pos, m1_rot, "IF-STBD")
        p_out_pos, _ = _if_world(bp_map["mod_4p1_truss_port_inboard.json"], p_in_pos, [0.0, 0.0, 90.0], "IF-PORT-OUTBOARD")
        s_out_pos, _ = _if_world(bp_map["mod_4s1_truss_stbd_inboard.json"], s_in_pos, [0.0, 0.0, -90.0], "IF-STBD-OUTBOARD")

        placed = {
            "m1": _world_parts(m1, m1_pos, m1_rot),
            "m4p1": _world_parts(bp_map["mod_4p1_truss_port_inboard.json"], p_in_pos, [0.0, 0.0, 90.0]),
            "m4p2": _world_parts(bp_map["mod_4p2_truss_port_solar.json"], p_out_pos, [0.0, 0.0, 90.0]),
            "m4s1": _world_parts(bp_map["mod_4s1_truss_stbd_inboard.json"], s_in_pos, [0.0, 0.0, -90.0]),
            "m4s2": _world_parts(bp_map["mod_4s2_truss_stbd_solar.json"], s_out_pos, [0.0, 0.0, -90.0]),
        }
        adj = {("m1", "m4p1"), ("m4p1", "m4p2"), ("m1", "m4s1"), ("m4s1", "m4s2")}
        adj |= {(b, a) for a, b in adj}
        keys = list(placed.keys())
        ov_count = 0
        for i in range(len(keys)):
            for j in range(i + 1, len(keys)):
                k1, k2 = keys[i], keys[j]
                if k1 == "m1" and k2 == "m1":
                    continue
                tol = 0.20 if (k1, k2) in adj else 0.05
                for id1, pn1, a1, b1 in placed[k1]:
                    for id2, pn2, a2, b2 in placed[k2]:
                        ox = min(b1[0], b2[0]) - max(a1[0], a2[0])
                        oy = min(b1[1], b2[1]) - max(a1[1], a2[1])
                        oz = min(b1[2], b2[2]) - max(a1[2], a2[2])
                        if ox > tol and oy > tol and oz > tol:
                            ov_count += 1
                            all_errors.append(f"MATE OVERLAP ({k1}:{id1} vs {k2}:{id2}): dx={ox:.3f} dy={oy:.3f} dz={oz:.3f}")
        print(
            f"[MATE] m1<->m4p1@({p_in_pos[0]:+.3f},{p_in_pos[1]:+.3f},{p_in_pos[2]:+.3f})->"
            f"m4p2@({p_out_pos[0]:+.3f},{p_out_pos[1]:+.3f},{p_out_pos[2]:+.3f}) | "
            f"m1<->m4s1@({s_in_pos[0]:+.3f},{s_in_pos[1]:+.3f},{s_in_pos[2]:+.3f})->"
            f"m4s2@({s_out_pos[0]:+.3f},{s_out_pos[1]:+.3f},{s_out_pos[2]:+.3f}) | overlaps={ov_count}"
        )

    return 1 if all_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
