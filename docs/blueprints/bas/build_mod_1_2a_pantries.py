#!/usr/bin/env python3
"""Build and verify B.A.S. v2 Mod 1 (Unified 6-Way Core), Mod 2A (100% FreeIva Hab/ECLSS),
and Mod 2LP/2LS (30,000-Snack Logistics Pantry Silos attached to Mod 1 Core's 6-Way Hub).
"""
from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
BAS_DIR = Path(__file__).resolve().parent
BLUEPRINTS_DIR = BAS_DIR.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(BAS_DIR) not in sys.path:
    sys.path.insert(0, str(BAS_DIR))

from bas_math import (
    compose_pose,
    get_node_y,
    make_part_entry,
    three_quat_to_unity_euler,
    verify_module_unlocked_and_meshes,
)
from tools.mu_parser import (
    PartConfigIndex,
    build_part_mesh,
    quat_from_axis_angle,
    quat_mul,
    quat_normalize,
    quat_rotate_vec,
    unity_euler_to_three_quat,
)


def stack_up(idx: PartConfigIndex, y_cursor: float, part_name: str, *, inverted: bool = False) -> tuple[float, float]:
    sp = idx.resolve(part_name)
    assert sp is not None, f"Missing part {part_name}"
    top_y = get_node_y(sp, "top")
    bot_y = get_node_y(sp, "bottom")
    if inverted:
        orig = y_cursor + top_y
        nxt = orig - bot_y
    else:
        orig = y_cursor - bot_y
        nxt = orig + top_y
    return round(orig, 5), round(nxt, 5)


def _rot_plus_z_out(az_deg: float) -> list[float]:
    """Rotate local +Z outward to azimuth az_deg (0=+Z, 90=+X, 180=-Z, -90=-X), keeping +Y=+Y."""
    q = quat_from_axis_angle((0.0, 1.0, 0.0), az_deg)
    return three_quat_to_unity_euler(q)


def _rot_plus_y_out(n_out: tuple[float, float, float]) -> list[float]:
    """Map local +Y -> n_out in X-Z plane, with local +Z -> +Y."""
    nx, _, nz = n_out
    ln = math.hypot(nx, nz)
    ey = (nx / ln, 0.0, nz / ln)
    ez = (0.0, 1.0, 0.0)
    ex = (ey[1] * ez[2] - ey[2] * ez[1], ey[2] * ez[0] - ey[0] * ez[2], ey[0] * ez[1] - ey[1] * ez[0])
    # Build quaternion from orthonormal columns ex, ey, ez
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
    return three_quat_to_unity_euler(quat_normalize(q))


def _rot_minus_x_out(az_deg: float) -> list[float]:
    """Map local -X outward along (sin(az), 0, cos(az)) while keeping +Y=+Y (for rcsblock-aero-5way-1)."""
    # Local -X is at az = -90 deg (i.e. (-1,0,0)), so rotate by az_deg + 90 around +Y
    q = quat_from_axis_angle((0.0, 1.0, 0.0), az_deg + 90.0)
    return three_quat_to_unity_euler(q)


def _bounds_all(idx: PartConfigIndex, parts: list[dict[str, Any]]) -> tuple[list[float], list[float]]:
    gmin = [1e9, 1e9, 1e9]
    gmax = [-1e9, -1e9, -1e9]
    cache: dict[str, Any] = {}
    for p in parts:
        pn = p["part_name"]
        if pn not in cache:
            cache[pn] = build_part_mesh(pn, idx)
        b = cache[pn]["bounds"]
        q = tuple(unity_euler_to_three_quat(*p["rot3d_deg"]))
        for x in (b["min"][0], b["max"][0]):
            for y in (b["min"][1], b["max"][1]):
                for z in (b["min"][2], b["max"][2]):
                    rx, ry, rz = quat_rotate_vec(q, (x, y, z))
                    for i, v in enumerate((p["pos3d"][0] + rx, p["pos3d"][1] + ry, p["pos3d"][2] + rz)):
                        gmin[i] = min(gmin[i], v)
                        gmax[i] = max(gmax[i], v)
    return [round(v, 4) for v in gmin], [round(v, 4) for v in gmax]


# =============================================================================
# MOD 1 CORE (v2): Unified 6-Way FreeIva Core Hub + Harbour + Aft Truss Anchor
# =============================================================================
def build_mod_1_core(idx: PartConfigIndex) -> dict[str, Any]:
    parts: list[dict[str, Any]] = []
    cid = 1

    def add(**kw: Any) -> dict[str, Any]:
        nonlocal cid
        e = make_part_entry(idx, callout=cid, **kw)
        parts.append(e)
        cid += 1
        return e

    y = 0.0
    # 1. Bottom inverted Clamp-O-Tron 'Grande' (IF-FORE @ local Y = 0.000 -> World Z = -2.282 m)
    orig, y = stack_up(idx, y, "restock-docking-375-1", inverted=True)
    add(
        pid="core_dock_fore",
        part_name="restock-docking-375-1",
        pos3d=[0.0, orig, 0.0],
        rot3d_deg=[0.0, 0.0, 180.0],
        symmetry="1× (Bottom Axial — IF-FORE Mate)",
        fuel_config="3.75 m Size3 Axial Port (IF-FORE) • Mates Mod 2A Habitation & ECLSS • FreeIva Passable",
        paw_tweaks=[
            "Mount inverted at bottom of VAB stack (mating face at Y=0.000 m, pointing -Y / world -Z Fore)",
            "Disable Fuel Crossfeed at launch; Autostrut -> Grandparent once assembled",
        ],
        why="Primary 3.75 m structural fore docking interface (IF-FORE) carrying Mod 2A Habitation and Mod 2B Pilgrim Centrifuge.",
        fill_color="#94a3b8",
        stroke_color="#334155",
    )

    # 2. Fore PXL-PPD Flat Adapter (3.75 m -> 2.5 m, FreeIva passthrough!)
    orig, y = stack_up(idx, y, "sspx-adapter-25-375-2", inverted=False)
    add(
        pid="core_adp_fore",
        part_name="sspx-adapter-25-375-2",
        pos3d=[0.0, orig, 0.0],
        rot3d_deg=[0.0, 0.0, 0.0],
        symmetry="1× (Fore 3.75->2.5 m Flat Transition)",
        fuel_config="FreeIva Passthrough Flat Adapter (3.75 m IF-FORE -> Unified 6-Way PPD-MULT Hub)",
        paw_tweaks=["Variant: White; Autostrut -> Grandparent"],
        why="Compact FreeIva-passable adapter connecting the 3.75 m fore spine directly into the Unified 6-Way Core Hub.",
        fill_color="#cbd5e1",
        stroke_color="#475569",
    )

    # 3. Unified 6-Way FreeIva Core Hub: PPD-MULT (sspx-hub-25-1, center Y_hub = 2.2820 m = World (0,0,0)!)
    orig, y = stack_up(idx, y, "sspx-hub-25-1", inverted=False)
    y_hub = orig
    assert abs(y_hub - 2.282) < 1e-4, f"Expected y_hub=2.282, got {y_hub}"
    add(
        pid="core_hub_6way",
        part_name="sspx-hub-25-1",
        pos3d=[0.0, y_hub, 0.0],
        rot3d_deg=[0.0, 0.0, 0.0],
        symmetry="1× (Unified 6-Way FreeIva Core Hub — World Origin)",
        fuel_config="6-Way FreeIva Pressurized Hub (±1.482 m faces) • +Y Science / -Y Airlock & ERV / ±X 60k-Snack Pantries",
        paw_tweaks=[
            "Variant: Regular (6-Way); defines Station World Origin (0, 0, 0) once rotated horizontal [-90, 0, 0]",
            "100% FreeIva shirt-sleeve junction: Fore Hab, Aft Harbour, Zenith Fate Lab, Nadir Cupola/ERV, Port/Stbd Pantry Silos",
        ],
        why="Unifies Zenith Science, Nadir Airlock/ERV, and Port/Starboard 30,000-Snack Pantry Silos onto one 100% FreeIva-passable 6-way hub.",
        fill_color="#e2e8f0",
        stroke_color="#334155",
    )

    # 4. Aft PXL-PPD Flat Adapter (inverted: 2.5 m top mates PPD-MULT, 3.75 m bottom faces +Y Aft, FreeIva passthrough!)
    orig, y = stack_up(idx, y, "sspx-adapter-25-375-2", inverted=True)
    add(
        pid="core_adp_aft",
        part_name="sspx-adapter-25-375-2",
        pos3d=[0.0, orig, 0.0],
        rot3d_deg=[0.0, 0.0, 180.0],
        symmetry="1× (Aft 2.5->3.75 m Flat Transition)",
        fuel_config="FreeIva Passthrough Flat Adapter (Unified 6-Way PPD-MULT Hub -> PXL-10 'Harbour' Control)",
        paw_tweaks=["Mount inverted (2.5 m face mates PPD-MULT top); Autostrut -> Grandparent"],
        why="Transitions the Unified 6-Way Core Hub directly back up to the full 3.75 m PXL-10 'Harbour' Station Control Centre.",
        fill_color="#cbd5e1",
        stroke_color="#475569",
    )

    # 5. PXL-10 'Harbour' Station Control Centre (5 crew, 40 kNm RW, 450 EC, FreeIva!)
    orig, y = stack_up(idx, y, "sspx-core-375-1", inverted=False)
    y_harbour = orig
    add(
        pid="core_harbour",
        part_name="sspx-core-375-1",
        pos3d=[0.0, y_harbour, 0.0],
        rot3d_deg=[0.0, 0.0, 0.0],
        symmetry="1× (Station Command Bridge)",
        resources={"ElectricCharge": 450.0},
        fuel_config="5 Crew Seats | 40 kNm Reaction Wheel | 450 EC | FreeIva Top & Bottom | Station Command Bridge",
        paw_tweaks=[
            "Launch uncrewed (0/5 crew) on Kronos 1; Surface Variant: White",
            "Sits directly aft of the Unified 6-Way Core Hub for central command access",
        ],
        why="Dedicated 5-seat station command bridge providing 40 kNm attitude authority immediately aft of the 6-way junction.",
        fill_color="#cbd5e1",
        stroke_color="#334155",
    )

    # 6. PXL-T1 Pressurized Aft Spine (7.802 m — isolates Aft Radiators/Trusses cleanly behind Pantry Silos!)
    orig, y = stack_up(idx, y, "sspx-tube-375-1", inverted=False)
    y_pxl_t1 = orig
    add(
        pid="core_pxl_t1",
        part_name="sspx-tube-375-1",
        pos3d=[0.0, y_pxl_t1, 0.0],
        rot3d_deg=[0.0, 0.0, 0.0],
        symmetry="1× (7.80 m Aft Thermal Standoff Spine)",
        fuel_config="7.80 m Pressurized FreeIva Corridor • Keeps Deployed TCS-Large Radiators +2.66 m Clear of Pantry Silos",
        paw_tweaks=["Surface Variant: White; Endcaps: Classic (BlackHandles); Autostrut -> Grandparent"],
        why="Provides 7.80 m of pressurized spine separation so deployed TCS-Large (10.83 m) and XR-500 (9.50 m) radiators clear the 6-way hub Pantry Silos by >2.6 m.",
        fill_color="#e2e8f0",
        stroke_color="#475569",
    )

    # 7. RC-XL001 Remote Guidance Unit (ROOT, 30 kNm, 5,000 EC, FreeIva passthrough!)
    orig, y = stack_up(idx, y, "restock-drone-core-375-1", inverted=False)
    y_rgu = orig
    add(
        pid="core_rgu",
        part_name="restock-drone-core-375-1",
        pos3d=[0.0, y_rgu, 0.0],
        rot3d_deg=[0.0, 0.0, 0.0],
        symmetry="1× (ROOT Avionics Ring)",
        resources={"ElectricCharge": 5000.0},
        fuel_config="ROOT Probe Core | 30 kNm RW (70 kNm Core Total) | 5,000 EC | FreeIva Passthrough",
        paw_tweaks=["RE-ROOT in VAB so RC-XL001 is ROOT; Hibernate in Warp = OFF"],
        why="Provides uncrewed autonomous launch/orbit control, 30 kNm CMG torque, and 5,000 EC while remaining FreeIva-passable.",
        fill_color="#64748b",
        stroke_color="#1e293b",
    )

    # 8-9. 2× Z-10K Rechargeable Battery Banks (20,000 EC, FreeIva passthrough!)
    for i in (1, 2):
        orig, y = stack_up(idx, y, "restock-battery-375-1", inverted=False)
        add(
            pid=f"core_battery_{i}",
            part_name="restock-battery-375-1",
            pos3d=[0.0, orig, 0.0],
            rot3d_deg=[0.0, 0.0, 0.0],
            symmetry=f"{i}/2 Stacked 3.75 m Battery Banks",
            resources={"ElectricCharge": 10000.0},
            fuel_config="10,000 EC (25,450 EC Core Total) • FreeIva Passthrough",
            paw_tweaks=["Full 10,000 EC at launch; eclipse reserve for core avionics & early ECLSS/ZBO"],
            why="Provides 20,000 EC (25,450 EC total core bank) in a FreeIva-passable 3.75 m ring.",
            fill_color="#eab308",
            stroke_color="#854d0e",
        )

    # 10. PXL-T2 Aft Truss Anchor Tube (3.930 m, center Y_truss = 17.190 m -> World Z = +14.908 m!)
    orig, y = stack_up(idx, y, "sspx-tube-375-2", inverted=False)
    y_truss = orig
    assert abs(y_truss - 17.190) < 1e-4, f"Expected y_truss=17.190, got {y_truss}"
    add(
        pid="core_pxl_t2_truss",
        part_name="sspx-tube-375-2",
        pos3d=[0.0, y_truss, 0.0],
        rot3d_deg=[0.0, 0.0, 0.0],
        symmetry="1× (Aft ISS Solar/Thermal Truss Anchor Bay)",
        fuel_config="3.93 m FreeIva Spine @ World Z=+14.908 m • Hosts ±X Truss Berths + Radial MP & Heavy RCS",
        paw_tweaks=[
            "Hosts IF-PORT (-X) & IF-STBD (+X) PPD-AR + Clamp-O-Tron Sr. at Y=17.190 m (World Z=+14.908 m)",
            "Hosts 4× Stratus-V radial MP tanks on ±Z (World ±Y) eliminating FreeIva-blocking service-tank-375",
        ],
        why="Anchors the ±X ISS Solar/Thermal Trusses 14.91 m aft of the 6-way Core Hub and eliminates the old FL-T9000 FreeIva blocker.",
        fill_color="#e2e8f0",
        stroke_color="#475569",
    )

    # 11. Top Aft Axial Clamp-O-Tron 'Grande' (IF-AFT @ local Y = 19.535 m -> World Z = +17.253 m!)
    orig, y_aft_face = stack_up(idx, y, "restock-docking-375-1", inverted=False)
    assert abs(y_aft_face - 19.535) < 1e-4, f"Expected y_aft_face=19.535, got {y_aft_face}"
    add(
        pid="core_dock_aft",
        part_name="restock-docking-375-1",
        pos3d=[0.0, orig, 0.0],
        rot3d_deg=[0.0, 0.0, 0.0],
        symmetry="1× (Top Axial — IF-AFT Mate)",
        fuel_config="3.75 m Size3 Axial Port (IF-AFT, World Z=+17.253 m) • Mates Mod 5 Propellant Depot Spine",
        paw_tweaks=["Mating face at local Y=19.535 m (World Z=+17.253 m); disable Crossfeed until depot transfers"],
        why="Primary 3.75 m aft structural docking interface (IF-AFT) carrying the 3-way Propellant Depot.",
        fill_color="#94a3b8",
        stroke_color="#334155",
    )

    # 12-15. Unified 6-Way Hub Radial Ports (4× Clamp-O-Tron Sr. snapped directly onto PPD-MULT faces!)
    # PPD-MULT faces at ±1.482 m; dockingPortLarge bottom=0.000, top=+0.290 -> face at ±1.772 m!
    # Under Mod 1 Core world rot [-90, 0, 0]: local (x, y, z) -> world (x, -z, y - 2.282):
    #   local -Z -> World +Y Zenith (IF-ZENITH)
    #   local +Z -> World -Y Nadir  (IF-NADIR)
    #   local -X -> World -X Port   (IF-ECLSS-PORT)
    #   local +X -> World +X Stbd   (IF-ECLSS-STBD)
    hub_ports = [
        ("core_dock_zenith", "IF-ZENITH", [0.0, y_hub, -1.482], [90.0, 0.0, 0.0], "Mod 3A 3.75 m Fate Lab & Vista Observatory (Kronos 1)"),
        ("core_dock_nadir", "IF-NADIR", [0.0, y_hub, 1.482], [-90.0, 0.0, 0.0], "Mod 3B Nadir Airlock, Cupola & Athena 3 ERV (Helios 2 Bay)"),
        ("core_dock_eclss_port", "IF-ECLSS-PORT", [-1.482, y_hub, 0.0], [0.0, 0.0, 90.0], "Mod 2LP Port 30,000-Snack Pantry Silo (Helios 2 Bay)"),
        ("core_dock_eclss_stbd", "IF-ECLSS-STBD", [1.482, y_hub, 0.0], [0.0, 0.0, -90.0], "Mod 2LS Stbd 30,000-Snack Pantry Silo (Helios 2 Bay)"),
    ]
    for pid, if_id, pos, rot, child_desc in hub_ports:
        add(
            pid=pid,
            part_name="dockingPortLarge",
            pos3d=pos,
            rot3d_deg=rot,
            symmetry=f"1× (Unified 6-Way Hub — {if_id} Clamp-O-Tron Sr.)",
            fuel_config=f"2.5 m Size2 FreeIva Port ({if_id}, face @ r=1.772 m) • Mates {child_desc}",
            paw_tweaks=[
                f"Stack-snap directly onto PPD-MULT {if_id} face (zero PPD-AR collar -> 100% FreeIva passable!)",
                "Disable Fuel Crossfeed during launch; Autostrut -> Grandparent after docking",
            ],
            why=f"Direct FreeIva-passable 2.5 m Clamp-O-Tron Sr. on the Unified 6-Way Core Hub mating {child_desc}.",
            fill_color="#94a3b8",
            stroke_color="#334155",
        )

    # 16-19. Aft ±X Truss Collars on PXL-T2 (Y = 17.190 m -> World Z = +14.908 m; unpressurized external truss!)
    for tag, sign, if_id, rot, desc in (
        ("stbd", +1.0, "IF-STBD", [0.0, 0.0, -90.0], "Mod 4S1/4S2 Starboard Thermal & Solar Truss"),
        ("port", -1.0, "IF-PORT", [0.0, 0.0, 90.0], "Mod 4P1/4P2 Port Thermal & Solar Truss"),
    ):
        add(
            pid=f"core_attach_{tag}",
            part_name="sspx-attach-25-1",
            pos3d=[sign * 1.827, y_truss, 0.0],
            rot3d_deg=rot,
            symmetry=f"1× ({if_id} 2.5 m Truss Saddle @ World Z=+14.908 m)",
            fuel_config=f"2.5 m Structural Truss Saddle ({if_id}, r_orig=1.827 m, r_top=2.413 m)",
            paw_tweaks=[f"Surface-attach flush onto PXL-T2 at Y={y_truss:.3f} m along {if_id} (unpressurized truss bulkhead)"],
            why=f"Structural 2.5 m bulkhead saddle on PXL-T2 anchoring {desc} well aft of the Pantry Silos.",
            fill_color="#cbd5e1",
            stroke_color="#475569",
        )
        add(
            pid=f"core_dock_{tag}",
            part_name="dockingPortLarge",
            pos3d=[sign * 2.413, y_truss, 0.0],
            rot3d_deg=rot,
            symmetry=f"1× ({if_id} Clamp-O-Tron Sr.)",
            fuel_config=f"2.5 m Size2 Docking Port ({if_id}, face @ r=2.703 m) • Mates {desc}",
            paw_tweaks=["Stack-snap onto PPD-AR top node; mates truss-octo-docking-25 (size2)"],
            why=f"Standard 2.5 m Size2 truss structural dock ({if_id}) mating {desc}.",
            fill_color="#94a3b8",
            stroke_color="#334155",
        )

    # 20-23. 4× Stratus-V Cylindrified MP Tanks on PXL-T2 ±Z faces (200 MP = 0.80 t; replaces FL-T9000!)
    # Seated at R = 1.860 m on smooth PXL-T2 ±Z walls (World ±Y — zero interference with ±X trusses or ±Z radiators!)
    for tag, z_sign, y_mp, az in (
        ("nadir_fore", +1.0, y_truss - 0.90, 0.0),
        ("nadir_aft", +1.0, y_truss + 0.90, 0.0),
        ("zenith_fore", -1.0, y_truss - 0.90, 180.0),
        ("zenith_aft", -1.0, y_truss + 0.90, 180.0),
    ):
        add(
            pid=f"core_mp_{tag}",
            part_name="rcsTankRadialLong",
            pos3d=[0.0, round(y_mp, 4), round(z_sign * 1.860, 4)],
            rot3d_deg=_rot_plus_z_out(az),
            symmetry="4× Radial on PXL-T2 ±Z Walls (200 MP Total = 0.80 t)",
            fuel_mass_t=0.20,
            resources={"MonoPropellant": 50.0},
            fuel_config="50 MP (0.200 t; 200 MP Core Total) • Replaces Non-FreeIva FL-T9000 Service Tank",
            paw_tweaks=["Mount symmetrically on PXL-T2 ±Z (World ±Y) walls; max radius 2.70 m matches truss collar span"],
            why="Supplies 200 MP for Mod 1 Core orbital trim/attitude without putting a non-FreeIva tank inline in the pressurized spine.",
            fill_color="#fef08a",
            stroke_color="#ca8a04",
        )

    # 24-27. 4× RQ-5x4 Heavy RCS Blocks on Z-10K ring (Y = 14.795 m, cardinal ±X/±Z — >1.0 m clear of PXL-T2 collars & MP tanks!)
    r_rcs = 1.874 + 0.125
    y_rcs_core = round(y_rgu + 0.433 + 0.215, 5)  # center of dual Z-10K battery rings
    for tag, nx, nz in (
        ("stbd", 1.0, 0.0),
        ("port", -1.0, 0.0),
        ("nadir", 0.0, 1.0),
        ("zenith", 0.0, -1.0),
    ):
        add(
            pid=f"core_rcs_{tag}",
            part_name="nflv-rcs-heavy-4x-1",
            pos3d=[round(r_rcs * nx, 5), y_rcs_core, round(r_rcs * nz, 5)],
            rot3d_deg=_rot_plus_y_out((nx, 0.0, nz)),
            symmetry=f"4× Radial Cardinal on Z-10K Bus ({tag})",
            fuel_config="10.0 kN Heavy 4-Way Monoprop RCS • Aligned to Principal Station Axes & Clear of Truss Collars",
            paw_tweaks=["4× cardinal symmetry on Z-10K battery ring (>1.0 m clear of PXL-T2 ±X truss collars & ±Z MP tanks)"],
            why="High-authority 4-way RCS cluster providing pure orthogonal 6-DOF attitude/translation during Mod 1 Core orbital checkout.",
            fill_color="#475569",
            stroke_color="#0f172a",
        )

    # 28-31. 4× Illuminator Mk1 Docking Floodlights on PXL-10 'Harbour' aimed forward toward the 6-Way Hub!
    # Local spotLight1_v2: base at Z=-0.214, lens points (-Y, +Z). Flip/aim forward (-Y) along 45° diagonals.
    r_spot = 1.88
    y_spot = round(y_harbour - 0.55, 4)
    for tag, az in (("ne", 45.0), ("nw", -45.0), ("sw", -135.0), ("se", 135.0)):
        ar = math.radians(az)
        q_az = quat_from_axis_angle((0.0, 1.0, 0.0), az)
        q_tilt = quat_from_axis_angle((1.0, 0.0, 0.0), 18.0)
        q = quat_normalize(quat_mul(q_az, q_tilt))
        rot = three_quat_to_unity_euler(q)
        off = quat_rotate_vec(q, (0.0, 0.012, -0.214))
        pos = [round(r_spot * math.sin(ar) - off[0], 5), round(y_spot - off[1], 5), round(r_spot * math.cos(ar) - off[2], 5)]
        add(
            pid=f"core_light_{tag}",
            part_name="spotLight1_v2",
            pos3d=pos,
            rot3d_deg=rot,
            symmetry=f"4× Diagonal Floodlights on PXL-10 'Harbour' ({tag})",
            fuel_config="Docking Target Illuminator Aimed Across Unified 6-Way Hub Berths",
            paw_tweaks=["Bind to Lights AG; illuminates Science, Airlock & Pantry docking rings in Kerbin shadow"],
            why="Floodlights all four radial 6-way hub docking collars during nightside assembly approaches.",
            fill_color="#fef08a",
            stroke_color="#a16207",
        )

    # 32-35. 4× Navigation Light Mk1 Orientation Beacons on RC-XL001 45° diagonals
    r_nav = 1.870
    for tag, az, lbl in (
        ("ne", 45.0, "Stbd-Nadir (Green)"),
        ("nw", -45.0, "Port-Nadir (Red)"),
        ("sw", -135.0, "Port-Zenith (Red)"),
        ("se", 135.0, "Stbd-Zenith (Green)"),
    ):
        ar = math.radians(az)
        add(
            pid=f"core_navlight_{tag}",
            part_name="navLight1",
            pos3d=[round(r_nav * math.sin(ar), 5), y_rgu, round(r_nav * math.cos(ar), 5)],
            rot3d_deg=_rot_plus_z_out(az),
            symmetry=f"4× Diagonal Orientation Beacon on RC-XL001 ({lbl})",
            fuel_config=f"Orientation Strobe • {lbl}",
            paw_tweaks=[f"Color: {lbl}; Double-Flash for night rendezvous roll reference"],
            why="Provides unmistakable visual roll/orientation cues on the station spine during dark-side assembly.",
            fill_color="#38bdf8",
            stroke_color="#0369a1",
        )

    # 36-37. 2× Communotron 16-S Fixed Omni Antennas on PXL-10 'Harbour' ±X
    for tag, sign, rot in (
        ("stbd", +1.0, [0.0, 0.0, -90.0]),
        ("port", -1.0, [0.0, 0.0, 90.0]),
    ):
        add(
            pid=f"core_comm_{tag}",
            part_name="SurfAntenna",
            pos3d=[round(sign * 1.940, 5), y_harbour, 0.0],
            rot3d_deg=rot,
            symmetry=f"2× Opposite Fixed Omni on PXL-10 'Harbour' ({tag})",
            fuel_config="250k Fixed Omni DIRECT (Aero-Proof LKO Telemetry & KSC Relay Link)",
            paw_tweaks=["Flush vertical dipole on PXL-10 ±X wall; always active from launch"],
            why="Provides dual-side zero-deploy CommNet coverage for Mod 1 Core from Kronos 1 launch through full station integration.",
            fill_color="#e2e8f0",
            stroke_color="#334155",
        )

    dry_t = round(sum(p["dry_mass_t"] for p in parts), 4)
    fuel_t = round(sum(p["fuel_mass_t"] for p in parts), 4)
    wet_t = round(dry_t + fuel_t, 4)
    cost = sum(p["cost"] for p in parts)
    rcs_dv = round(240.0 * 9.80665 * math.log(wet_t / dry_t), 1)
    gmin, gmax = _bounds_all(idx, parts)

    return {
        "schema_version": 1,
        "mode": "vab",
        "id": "bas_mod_1_core",
        "name": "B.A.S. v2 Mod 1 — Unified 6-Way Core & Command Spine",
        "designation": "OOPS-BAS2-M1",
        "subtitle": (
            f"Launch 1 (Kronos 1 <= 57 t) • {len(parts)} Parts • {dry_t:.2f} t Dry / {wet_t:.2f} t Wet • "
            f"{y_aft_face:.2f} m Tall × {gmax[0]-gmin[0]:.2f} m Span • Unified 6-Way FreeIva Core Hub "
            f"(+Y Science / -Y Airlock & ERV / ±X 60k-Snack Pantries) • PXL-10 'Harbour' • "
            f"Aft ±X Truss Anchor (+14.91 m) • 70 kNm RW • 25,450 EC • 200 MP"
        ),
        "program": "B.A.S. v2 (OOPS-BAS-02)",
        "facility": "VAB",
        "gravity_ms2": 9.80665,
        "docking_contract": {
            "module_id": "bas_mod_1_core",
            "is_root_module": True,
            "parent_interface": None,
            "world_origin_offset": [0.0, 0.0, -round(y_hub, 5)],
            "world_rot3d_deg": [-90.0, 0.0, 0.0],
            "exposed_interfaces": {
                "IF-FORE": {
                    "local_pos": [0.0, 0.0, 0.0],
                    "local_dir": [0.0, -1.0, 0.0],
                    "port_part": "restock-docking-375-1",
                    "port_type": "size3",
                },
                "IF-AFT": {
                    "local_pos": [0.0, round(y_aft_face, 5), 0.0],
                    "local_dir": [0.0, 1.0, 0.0],
                    "port_part": "restock-docking-375-1",
                    "port_type": "size3",
                },
                "IF-ZENITH": {
                    "local_pos": [0.0, round(y_hub, 5), -1.772],
                    "local_dir": [0.0, 0.0, -1.0],
                    "port_part": "dockingPortLarge",
                    "port_type": "size2",
                },
                "IF-NADIR": {
                    "local_pos": [0.0, round(y_hub, 5), 1.772],
                    "local_dir": [0.0, 0.0, 1.0],
                    "port_part": "dockingPortLarge",
                    "port_type": "size2",
                },
                "IF-ECLSS-PORT": {
                    "local_pos": [-1.772, round(y_hub, 5), 0.0],
                    "local_dir": [-1.0, 0.0, 0.0],
                    "port_part": "dockingPortLarge",
                    "port_type": "size2",
                },
                "IF-ECLSS-STBD": {
                    "local_pos": [1.772, round(y_hub, 5), 0.0],
                    "local_dir": [1.0, 0.0, 0.0],
                    "port_part": "dockingPortLarge",
                    "port_type": "size2",
                },
                "IF-PORT": {
                    "local_pos": [-2.703, round(y_truss, 5), 0.0],
                    "local_dir": [-1.0, 0.0, 0.0],
                    "port_part": "dockingPortLarge",
                    "port_type": "size2",
                },
                "IF-STBD": {
                    "local_pos": [2.703, round(y_truss, 5), 0.0],
                    "local_dir": [1.0, 0.0, 0.0],
                    "port_part": "dockingPortLarge",
                    "port_type": "size2",
                },
            },
        },
        "dimensions": {
            "length_m": round(y_aft_face, 4),
            "standing_height_m": round(y_aft_face, 4),
            "core_diameter_m": 3.75,
            "stowed_diameter_m": round(max(gmax[0] - gmin[0], gmax[2] - gmin[2]), 3),
            "hub_to_truss_spacing_m": round(y_truss - y_hub, 4),
            "kronos1_lko_cap_t": 57.0,
            "kronos1_payload_margin_t": round(57.0 - wet_t, 2),
            "crew_capacity": 5,
            "reaction_wheel_knm": 70.0,
            "battery_ec": 25450,
            "monoprop_units": 200,
            "rcs_vac_dv_ms": rcs_dv,
            "total_cost_funds": cost,
            "freeiva_passable": True,
        },
        "staging": [
            {
                "stage": 0,
                "name": "B.A.S. v2 Mod 1 Unified 6-Way Orbital Core (200 × 200 km Equatorial LKO)",
                "engine": "4× RQ-5x4 Heavy Monoprop RCS + 70 kNm Reaction Wheels",
                "propellant": "200 MP (0.80 t in 4× Stratus-V) • 25,450 EC (2× Z-10K + RC-XL001 + Harbour)",
                "wet_mass_t": wet_t,
                "burnout_mass_t": dry_t,
                "dry_mass_t": dry_t,
                "vac_dv_ms": rcs_dv,
                "kerbin_twr": 0.0,
            }
        ],
        "views": {
            "side": {
                "title": "B.A.S. v2 MOD 1 — UNIFIED 6-WAY FREEIVA CORE & AFT TRUSS SPINE",
                "subtitle": f"{len(parts)} Parts • {dry_t:.2f} t Dry / {wet_t:.2f} t Wet (Kronos 1 <= 57 t) • {y_aft_face:.2f} m Tall • 14.91 m Hub-to-Truss Clearance",
                "y_min": -3.5,
                "y_max": 3.5,
                "z_min": -0.5,
                "z_max": round(y_aft_face + 0.8, 1),
            }
        },
        "checklist": [
            "RE-ROOT: Set RC-XL001 (core_rgu) as ROOT part so Kronos 1 launches uncrewed (0/5 crew) with full autonomous SAS.",
            "UNIFIED 6-WAY FREEIVA HUB: Verify PXL-PPD Flat -> PPD-MULT (6-Way Regular) -> PXL-PPD Flat with 4× Clamp-O-Tron Sr. snapped DIRECTLY onto PPD-MULT faces (no PPD-AR collars!) for IF-ZENITH, IF-NADIR, IF-ECLSS-PORT, and IF-ECLSS-STBD.",
            "AFT TRUSS SPACING: Verify PXL-T2 carries ±X PPD-AR + Clamp-O-Tron Sr. (IF-PORT/IF-STBD) at Y=17.190 m (14.91 m aft of 6-way hub) so deployed TCS-Large radiators clear the Pantry Silos by +2.66 m.",
            "FREEIVA COMPLIANCE: Zero inline service-tank-375; 4× Stratus-V radial MP tanks sit on PXL-T2 ±Z walls (200 MP). All 8 docking ports Crossfeed OFF at launch; fly atop Kronos 1 inside 5.6 m flared 5.0 m fairing to 200 × 200 km 0.0° LKO.",
        ],
        "parts": parts,
    }


# =============================================================================
# MOD 2A HAB & ECLSS (v2): 100% FreeIva (No Pantry Hub, No FL-T9000, No S-4500!)
# =============================================================================
def build_mod_2a_hab_eclss(idx: PartConfigIndex) -> dict[str, Any]:
    parts: list[dict[str, Any]] = []
    cid = 1

    def add(**kw: Any) -> dict[str, Any]:
        nonlocal cid
        e = make_part_entry(idx, callout=cid, **kw)
        parts.append(e)
        cid += 1
        return e

    y = 0.0
    # 1. Bottom inverted Clamp-O-Tron 'Grande' (mates Mod 1 Core IF-FORE @ World Z = -2.282 m)
    orig, y = stack_up(idx, y, "restock-docking-375-1", inverted=True)
    add(
        pid="hab_dock_aft",
        part_name="restock-docking-375-1",
        pos3d=[0.0, orig, 0.0],
        rot3d_deg=[0.0, 0.0, 180.0],
        symmetry="1× (Bottom Axial — Mates IF-FORE)",
        fuel_config="3.75 m Size3 Mating Port (Inverted, Face @ Y=0.000 m) • Docks to Mod 1 IF-FORE • FreeIva Passable",
        paw_tweaks=["Mount inverted at Y=0.000 m; disable Crossfeed during launch; Autostrut -> Grandparent post-dock"],
        why="Structural 3.75 m FreeIva-passable aft mating port locking Mod 2A onto Mod 1 Core IF-FORE.",
        fill_color="#94a3b8",
        stroke_color="#334155",
    )

    # 2. PXL-1 'Hostel' Deep-Space Habitation Module (12 crew, SoilRecycler(12), 600 Soil, FreeIva!)
    orig, y = stack_up(idx, y, "sspx-habitation-375-1", inverted=False)
    add(
        pid="hab_hostel",
        part_name="sspx-habitation-375-1",
        pos3d=[0.0, orig, 0.0],
        rot3d_deg=[0.0, 0.0, 0.0],
        symmetry="1× (Primary 12-Crew Quarters)",
        resources={"Soil": 0.0},
        fuel_config="12 Crew Seats | SoilRecycler (12 Crew, 36 Soil/d @ 3.0 EC/s) | 0/600 Soil at Launch | FreeIva Top & Bottom",
        paw_tweaks=["Launch uncrewed (0/12) with 0/600 Soil; activate SoilRecycler once station solar power is online"],
        why="Primary 12-kerbal pressurized living quarters with integrated 12-kerbal closed-loop Soil Recycler.",
        fill_color="#e2e8f0",
        stroke_color="#475569",
    )

    # 3. PXL-R4NCH-3R Hydroponics Module (3 crew, 130% SoilRecycler(3), 300 Soil, FreeIva!)
    orig, y = stack_up(idx, y, "sspx-greenhouse-375-1", inverted=False)
    add(
        pid="hab_greenhouse",
        part_name="sspx-greenhouse-375-1",
        pos3d=[0.0, orig, 0.0],
        rot3d_deg=[0.0, 0.0, 0.0],
        symmetry="1× (130% Closed-Loop Hydroponics)",
        resources={"Soil": 0.0},
        fuel_config="3 Crew Seats | 130% Hydroponic SoilRecycler (3 Crew @ 3.9 EC/s) + SnackProcessor | 0/300 Soil | FreeIva",
        paw_tweaks=["Launch uncrewed (0/3) with 0/300 Soil; open greenhouse shutters once Mod 4 solar wings deploy"],
        why="Provides 130%-efficiency hydroponic Snacks regeneration and fresh greenery right beside primary crew quarters.",
        fill_color="#86efac",
        stroke_color="#15803d",
    )

    # 4. PXL-3 'Asylum' Storm Cellar Module (6 crew, SoilRecycler(6), 750 EC, 1,500 MP B9 tank, 100% FreeIva!)
    # Replaces BOTH service-tank-375 AND snackTin4500 FreeIva blockers!
    orig, y = stack_up(idx, y, "sspx-habitation-375-3", inverted=False)
    y_asylum = orig
    add(
        pid="hab_storm_cellar",
        part_name="sspx-habitation-375-3",
        pos3d=[0.0, y_asylum, 0.0],
        rot3d_deg=[0.0, 0.0, 0.0],
        symmetry="1× (Storm Cellar & Integrated 1,500 MP Tug Reserve — 100% FreeIva)",
        dry_mass_t=4.5875,
        fuel_mass_t=6.0,
        resources={"MonoPropellant": 1500.0, "ElectricCharge": 750.0, "Soil": 0.0},
        fuel_config="6 Crew | SoilRecycler(6) | 750 EC | B9 Tank = MonoPropellant (1,500 MP = 6.0 t) | FreeIva Top & Bottom",
        paw_tweaks=[
            "B9 tankSwitch: MonoPropellant (1,500/1,500 MP = 6.00 t, net dry mass 4.588 t); replaces FreeIva-blocking FL-T9000 & S-4500!",
            "Launch uncrewed (0/6) with 0/300 Soil; powers Mod 2A self-docking and adds 1,500 MP station reserve",
        ],
        why="Eliminates the v1 FL-T9000 and S-4500 FreeIva blockers while adding 6 crew seats, SoilRecycler(6), 750 EC, and 1,500 MP in a 100% passable 3.75 m storm shelter.",
        variant_name="MonoPropellant",
        fill_color="#fde68a",
        stroke_color="#92400e",
    )

    # 5. RC-XL001 Remote Guidance Unit (ROOT, 30 kNm, 5,000 EC, FreeIva passthrough!)
    orig, y = stack_up(idx, y, "restock-drone-core-375-1", inverted=False)
    y_rgu = orig
    add(
        pid="hab_rgu",
        part_name="restock-drone-core-375-1",
        pos3d=[0.0, y_rgu, 0.0],
        rot3d_deg=[0.0, 0.0, 0.0],
        symmetry="1× (ROOT Free-Flyer Avionics)",
        resources={"ElectricCharge": 5000.0},
        fuel_config="ROOT Probe Core | 30 kNm RW | 5,000 EC | FreeIva Passthrough",
        paw_tweaks=["RE-ROOT in VAB so RC-XL001 is ROOT; control from bottom hab_dock_aft during IF-FORE docking"],
        why="Provides autonomous Kronos 1 orbital docking control, +30 kNm CMG torque, and +5,000 EC with full FreeIva pass-through.",
        fill_color="#64748b",
        stroke_color="#1e293b",
    )

    # 6. Top Fore Axial Clamp-O-Tron 'Grande' (IF-HAB-FORE @ local Y = 8.973 m -> World Z = -11.255 m!)
    orig, y_fore_face = stack_up(idx, y, "restock-docking-375-1", inverted=False)
    assert abs(y_fore_face - 8.973) < 1e-4, f"Expected y_fore_face=8.973, got {y_fore_face}"
    add(
        pid="hab_dock_fore",
        part_name="restock-docking-375-1",
        pos3d=[0.0, orig, 0.0],
        rot3d_deg=[0.0, 0.0, 0.0],
        symmetry="1× (Top Axial — IF-HAB-FORE Mate)",
        fuel_config=f"3.75 m Size3 Forward Port (IF-HAB-FORE, World Z=-11.255 m) • Mates Mod 2B Pilgrim & Helios 2 Terminal",
        paw_tweaks=["Mating face at local Y=8.973 m (World Z=-11.255 m); Autostrut -> Grandparent post-dock"],
        why="Exposes IF-HAB-FORE cleanly 11.26 m ahead of the Core Hub so Pilgrim's deployed ring clears Athena 3 ERV by +4.95 m.",
        fill_color="#94a3b8",
        stroke_color="#334155",
    )

    # 7-10. 4× RV-105x5 5-Way Aero RCS Blocks on PXL-3 'Asylum' cardinal ±X/±Z (mid-barrel R = 1.910 m)
    r_rcs = 1.910
    for tag, az, lbl in (
        ("port", -90.0, "-X Port"),
        ("stbd", 90.0, "+X Stbd"),
        ("zenith", 0.0, "+Z Local / World +Y Zenith"),
        ("nadir", 180.0, "-Z Local / World -Y Nadir"),
    ):
        ar = math.radians(az)
        add(
            pid=f"hab_rcs_{tag}",
            part_name="rcsblock-aero-5way-1",
            pos3d=[round(r_rcs * math.sin(ar), 5), y_asylum, round(r_rcs * math.cos(ar), 5)],
            rot3d_deg=_rot_minus_x_out(az),
            symmetry=f"4× Cardinal RCS on PXL-3 'Asylum' ({lbl})",
            fuel_config="0.7 kN 5-Way Aero Monoprop RCS • Smooth 6-DOF IF-FORE Docking Translation",
            paw_tweaks=["4× radial cardinal symmetry on PXL-3 'Asylum'; disable RCS after rigid mate"],
            why="Provides smooth decoupled 6-DOF translation for autonomous Mod 2A docking onto Mod 1 IF-FORE.",
            fill_color="#475569",
            stroke_color="#0f172a",
        )

    # 11-14. 4× Navigation Light Mk1 Orientation Beacons on RC-XL001 45° diagonals
    r_nav = 1.870
    for tag, az, lbl in (
        ("ne", 45.0, "Stbd-Zenith (Green)"),
        ("nw", -45.0, "Port-Zenith (Red)"),
        ("sw", -135.0, "Port-Nadir (Red)"),
        ("se", 135.0, "Stbd-Nadir (Green)"),
    ):
        ar = math.radians(az)
        add(
            pid=f"hab_navlight_{tag}",
            part_name="navLight1",
            pos3d=[round(r_nav * math.sin(ar), 5), y_rgu, round(r_nav * math.cos(ar), 5)],
            rot3d_deg=_rot_plus_z_out(az),
            symmetry=f"4× Diagonal Beacon on RC-XL001 ({lbl})",
            fuel_config=f"Orientation Strobe • {lbl} • Guides Mod 2B Pilgrim Docking",
            paw_tweaks=[f"Color: {lbl}; Double-Flash on RC-XL001 collar below IF-HAB-FORE"],
            why="Marks IF-HAB-FORE roll alignment for Mod 2B Pilgrim Centrifuge docking.",
            fill_color="#38bdf8",
            stroke_color="#0369a1",
        )

    # 15-16. 2× Communotron 16-S Fixed Omni Antennas on PXL-3 'Asylum' at 45° diagonals (clear of RCS)
    # Wait: mount vertically on ±X at Y = y_asylum + 0.0? No, RCS are at cardinal ±X/±Z -> mount 16-S at +45° / -135°!
    for tag, az in (("ne", 45.0), ("sw", -135.0)):
        ar = math.radians(az)
        nx, nz = math.sin(ar), math.cos(ar)
        # Local SurfAntenna: base at (0,-0.05,0), dipole along X. Map local +Y -> (nx,0,nz) and local +X -> +Y (vertical!).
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
        add(
            pid=f"hab_comm_{tag}",
            part_name="SurfAntenna",
            pos3d=[round(r_ant * nx, 5), y_asylum, round(r_ant * nz, 5)],
            rot3d_deg=rot,
            symmetry=f"2× Opposite Fixed Omni on PXL-3 'Asylum' ({tag} 45° diagonal)",
            fuel_config="250k Fixed Omni DIRECT (Aero-Proof LKO Assembly Telemetry)",
            paw_tweaks=["Flush vertical dipole on PXL-3 diagonal wall; clear of cardinal RCS blocks"],
            why="Maintains zero-blind-spot CommNet control during uncrewed Kronos 1 delivery and IF-FORE docking.",
            fill_color="#38bdf8",
            stroke_color="#0284c7",
        )

    dry_t = round(sum(p["dry_mass_t"] for p in parts), 4)
    fuel_t = round(sum(p["fuel_mass_t"] for p in parts), 4)
    wet_t = round(dry_t + fuel_t, 4)
    cost = sum(p["cost"] for p in parts)
    rcs_dv = round(240.0 * 9.80665 * math.log(wet_t / dry_t), 1)
    gmin, gmax = _bounds_all(idx, parts)

    return {
        "schema_version": 1,
        "mode": "vab",
        "id": "bas_mod_2a_hab_eclss",
        "name": "B.A.S. v2 Mod 2A — 21-Crew Habitation, 80% ECLSS & Storm Cellar",
        "designation": "OOPS-BAS2-M2A",
        "subtitle": (
            f"Launch 2 (Kronos 1 <= 57 t, Unflared 5.0 m Fairing!) • {len(parts)} Parts • "
            f"{dry_t:.2f} t Dry / {wet_t:.2f} t Wet • {y_fore_face:.2f} m Tall × {gmax[0]-gmin[0]:.2f} m Dia • "
            f"21 Crew (PXL-1 Hostel + PXL-R4NCH-3R + PXL-3 Asylum) • 100% FreeIva • 1,500 MP • 5,750 EC • 30 kNm"
        ),
        "program": "B.A.S. v2 (OOPS-BAS-02)",
        "facility": "VAB",
        "gravity_ms2": 9.80665,
        "docking_contract": {
            "module_id": "bas_mod_2a_hab_eclss",
            "is_root_module": False,
            "parent_interface": "IF-FORE",
            "child_mate_local_pos": [0.0, 0.0, 0.0],
            "child_mate_local_dir": [0.0, -1.0, 0.0],
            "child_mate_port_part": "restock-docking-375-1",
            "child_mate_port_type": "size3",
            "exposed_interfaces": {
                "IF-HAB-FORE": {
                    "local_pos": [0.0, round(y_fore_face, 5), 0.0],
                    "local_dir": [0.0, 1.0, 0.0],
                    "port_part": "restock-docking-375-1",
                    "port_type": "size3",
                }
            },
        },
        "dimensions": {
            "length_m": round(y_fore_face, 4),
            "standing_height_m": round(y_fore_face, 4),
            "core_diameter_m": 3.75,
            "stowed_diameter_m": round(max(gmax[0] - gmin[0], gmax[2] - gmin[2]), 3),
            "kronos1_lko_cap_t": 57.0,
            "kronos1_payload_margin_t": round(57.0 - wet_t, 2),
            "crew_capacity": 21,
            "soil_recycler_capacity": 21,
            "soil_capacity_units": 1200,
            "reaction_wheel_knm": 30.0,
            "battery_ec": 5750,
            "monoprop_units": 1500,
            "rcs_vac_dv_ms": rcs_dv,
            "total_cost_funds": cost,
            "freeiva_passable": True,
        },
        "staging": [
            {
                "stage": 0,
                "name": "B.A.S. v2 Mod 2A Free-Flyer (Rendezvous & Hard-Dock to Mod 1 IF-FORE @ 200 km LKO)",
                "engine": "4× RV-105x5 5-Way Aero RCS + 30 kNm RC-XL001 RW",
                "propellant": "1,500 MP (6.00 t in PXL-3 'Asylum' B9 Monoprop) • 5,750 EC • 0/1,200 Soil",
                "wet_mass_t": wet_t,
                "burnout_mass_t": dry_t,
                "dry_mass_t": dry_t,
                "vac_dv_ms": rcs_dv,
                "kerbin_twr": 0.0,
            }
        ],
        "views": {
            "side": {
                "title": "B.A.S. v2 MOD 2A — 100% FREEIVA HABITATION, 80% ECLSS & STORM CELLAR",
                "subtitle": f"{len(parts)} Parts • {dry_t:.2f} t Dry / {wet_t:.2f} t Wet (Kronos 1 <= 57 t) • 21 Crew • Zero FreeIva Blockers",
                "y_min": -3.0,
                "y_max": 3.0,
                "z_min": -0.5,
                "z_max": round(y_fore_face + 0.8, 1),
            }
        },
        "checklist": [
            "RE-ROOT: Set RC-XL001 (hab_rgu) as ROOT part for uncrewed Kronos 1 launch and autonomous IF-FORE docking.",
            "FREEIVA BLOCKER FIXES APPLIED: Separate Pantry Hub moved to Mod 1 Core's Unified 6-Way Hub; FL-T9000 & S-4500 removed and replaced with 100% FreeIva PXL-3 'Asylum' (B9 tankSwitch = MonoPropellant, 1,500 MP = 6.0 t, 6 crew, SoilRecycler(6)).",
            "LAUNCH MASS & FAIRING: 26.52 t wet (30.5 t Kronos 1 margin) and 4.08 m max diameter — fits cleanly inside an unflared 5.0 m Kronos 1 fairing!",
            "DOCKING: Control from bottom hab_dock_aft and hard-dock to Mod 1 IF-FORE (World Z=-2.282 m); exposes IF-HAB-FORE at World Z=-11.255 m for Mod 2B Pilgrim.",
        ],
        "parts": parts,
    }


# =============================================================================
# MOD 2LP & 2LS (v2): Re-target Docking Contract to Mod 1 Core 6-Way Hub (±1.772, 0, 0)
# =============================================================================
def update_pantry_silo(side: str) -> dict[str, Any]:
    is_port = side == "port"
    fname = "mod_2lp_snacks_port.json" if is_port else "mod_2ls_snacks_stbd.json"
    sign = -1.0 if is_port else +1.0
    if_id = "IF-ECLSS-PORT" if is_port else "IF-ECLSS-STBD"
    w_rot = [0.0, 0.0, 90.0] if is_port else [0.0, 0.0, -90.0]
    side_lbl = "Port" if is_port else "Stbd"
    dir_lbl = "-X (Port)" if is_port else "+X (Starboard)"

    p = BAS_DIR / fname
    data = json.loads(p.read_text(encoding="utf-8"))
    data["program"] = "B.A.S. v2 (OOPS-BAS-02)"
    data["subtitle"] = (
        f"Launch {'3' if is_port else '4'} (Helios 2 Mk4 Bay <= 40.0 t OR Kronos 1 <= 57 t) • "
        f"{len(data['parts'])} Parts • 9.19 t Dry / 39.59 t Wet • 30,000 Snacks (63,750 Station Total = 20.8 yr @ 80% ECLSS) • "
        f"8.81 m L × 4.18 m W × 2.83 m H • 100% FreeIva Direct Mate to Mod 1 Core 6-Way Hub ({if_id})"
    )
    dc = data["docking_contract"]
    dc["parent_interface"] = if_id
    dc["parent_module"] = "mod_1_core"
    dc["expected_world_mate_pos"] = [round(sign * 1.772, 5), 0.0, 0.0]
    dc["world_rot3d_deg"] = w_rot
    if dc.get("visiting_berths"):
        vb = dc["visiting_berths"][0]
        vb["world_pos"] = [round(sign * (1.772 + 8.808), 5), 0.0, 0.0]
        vb["world_dir"] = [sign, 0.0, 0.0]
        vb["clearance_notes"] = (
            f"Unobstructed {dir_lbl} size2 berth at World [{sign * 10.580:+.3f}, 0.000, 0.000]; "
            f"silo Z=[-1.414,+1.414] m sits +2.66 m forward of deployed TCS-Large radiators (Z=+4.08 m) "
            f"and +15.72 m aft of deployed PXL-F 'Pilgrim' ring (Z=-17.13 m)."
        )
    data["checklist"][2] = (
        f"RELEASE & AUTONOMOUS BERTHING: Release at 100 m B.A.S. standoff, confirm 16-S omni CommNet lock, "
        f"set Control From Here on bottom inverted Clamp-O-Tron Sr., and dock directly onto Mod 1 Core Unified 6-Way Hub {if_id} "
        f"with MP tanks oriented Zenith/Nadir (±Y) and {'Red (Port)' if is_port else 'Green (Starboard)'} beacons active."
    )
    data["staging"][0]["name"] = (
        f"B.A.S. v2 Mod {'2LP' if is_port else '2LS'} — {side_lbl} 30k-Snack Pantry Silo (Helios 2 Bay -> Mod 1 Core {if_id})"
    )
    for part in data["parts"]:
        if part["id"].endswith("_dock_mate"):
            part["why"] = f"Rigid 2.5 m size2 FreeIva-passable interface mating directly onto Mod 1 Core Unified 6-Way Hub {if_id}."
            part["paw_tweaks"][0] = f"Inverted bottom docking port (node_stack_top @ Y=0.000 m facing -Y to mate Mod 1 Core {if_id})"
        elif part["id"].endswith("_crg_upper"):
            part["why"] = "Doubles silo capacity to 30,000 Snacks (63,750 total B.A.S. v2 Snacks = 20.8 Kerbin yr for 12 crew @ 80% recycling) inside a FreeIva walk-through cargo module."
    return data


def _write_and_link(fname: str, link_name: str, bp: dict[str, Any]) -> None:
    out = BAS_DIR / fname
    link = BLUEPRINTS_DIR / link_name
    out.write_text(json.dumps(bp, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    rel = Path("bas") / fname
    if link.is_symlink() or link.exists():
        link.unlink()
    os.symlink(rel, link)
    cnt, errs = verify_module_unlocked_and_meshes(out)
    if errs:
        raise RuntimeError(f"{fname} verification errors: {errs}")
    st = bp["staging"][0]
    print(f"  [OK] {fname:28s} | {cnt:2d} parts | dry={st['dry_mass_t']:5.2f}t | wet={st['wet_mass_t']:5.2f}t")


def main() -> int:
    idx = PartConfigIndex.load()
    print("=== BUILDING B.A.S. v2 CORE, HAB/ECLSS & PANTRY SILOS ===")
    _write_and_link("mod_1_core.json", "bas_mod_1_core.json", build_mod_1_core(idx))
    _write_and_link("mod_2a_hab_eclss.json", "bas_mod_2a_hab_eclss.json", build_mod_2a_hab_eclss(idx))
    _write_and_link("mod_2lp_snacks_port.json", "bas_mod_2lp_snacks_port.json", update_pantry_silo("port"))
    _write_and_link("mod_2ls_snacks_stbd.json", "bas_mod_2ls_snacks_stbd.json", update_pantry_silo("stbd"))
    print("[PASS] Mod 1, Mod 2A, Mod 2LP, Mod 2LS verified (0 locked parts, 0 fallbacks).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
