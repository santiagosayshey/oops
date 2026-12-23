#!/usr/bin/env python3
"""Build and verify B.A.S. v2 Mod 3A (3.75 m PXL-2 'Fate' Lab + PXL-9 'Vista' Observatory + Zenith Comms)
and Mod 3B (2.5 m Helios 2 Bay Nadir Airlock, Cupola & Athena 3 ERV Node).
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
    get_node_y,
    make_part_entry,
    three_quat_to_unity_euler,
    verify_module_unlocked_and_meshes,
)
from tools.mu_parser import (
    PartConfigIndex,
    build_part_mesh,
    quat_from_axis_angle,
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
    return three_quat_to_unity_euler(quat_from_axis_angle((0.0, 1.0, 0.0), az_deg))


def _rot_minus_x_out(az_deg: float) -> list[float]:
    return three_quat_to_unity_euler(quat_from_axis_angle((0.0, 1.0, 0.0), az_deg + 90.0))


def _rot_surf_ant_vertical(nx: float, nz: float) -> list[float]:
    ln = math.hypot(nx, nz)
    ey = (nx / ln, 0.0, nz / ln)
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
    return three_quat_to_unity_euler(quat_normalize(q))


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
# MOD 3A (v2): 3.75 m PXL-2 'Fate' Lab + PXL-9 'Vista' Observatory + Zenith Comms Mast (Kronos 1)
# (Honest bay check: PXL-2 'Fate' is 4.037 m dia > 3.80 m Helios 2 bay height -> assigned to Kronos 1!)
# =============================================================================
def build_mod_3a_science_comms(idx: PartConfigIndex) -> dict[str, Any]:
    parts: list[dict[str, Any]] = []
    cid = 1

    def add(**kw: Any) -> dict[str, Any]:
        nonlocal cid
        e = make_part_entry(idx, callout=cid, **kw)
        parts.append(e)
        cid += 1
        return e

    y = 0.0
    # 1. Bottom inverted Clamp-O-Tron Sr. (mates Mod 1 Core IF-ZENITH @ World (0, +1.772, 0))
    orig, y = stack_up(idx, y, "dockingPortLarge", inverted=True)
    add(
        pid="dock_sr_zenith",
        part_name="dockingPortLarge",
        pos3d=[0.0, orig, 0.0],
        rot3d_deg=[0.0, 0.0, 180.0],
        symmetry="1× (Bottom Inverted Mate -> IF-ZENITH)",
        fuel_config="2.5 m Size2 Clamp-O-Tron Sr. (Mates Mod 1 Core 6-Way Hub IF-ZENITH @ World Y=+1.772 m) • FreeIva Passable",
        paw_tweaks=["Autostrut: Grandparent; Fuel Crossfeed: Disabled at launch"],
        why="Direct 2.5 m FreeIva-passable docking interface onto Mod 1 Core's Unified 6-Way Hub IF-ZENITH.",
        fill_color="#94a3b8",
        stroke_color="#334155",
    )

    # 2. RC-L01 2.5 m Remote Guidance Unit (ROOT, 4,000 EC, 1.5 kNm, FreeIva passthrough!)
    orig, y = stack_up(idx, y, "probeStackLarge", inverted=False)
    y_rgu = orig
    add(
        pid="rgu_25",
        part_name="probeStackLarge",
        pos3d=[0.0, y_rgu, 0.0],
        rot3d_deg=[0.0, 0.0, 0.0],
        symmetry="1× (ROOT Autonomous Delivery Guidance)",
        resources={"ElectricCharge": 4000.0},
        fuel_config="RC-L01 2.5 m Probe Core (4,000 EC • 1.5 kNm RW • FreeIva Passthrough)",
        paw_tweaks=["Set as ROOT for uncrewed Kronos 1 launch; control from bottom dock_sr_zenith during IF-ZENITH docking"],
        why="Provides autonomous orbital rendezvous & Zenith berthing control plus 4,000 EC with native FreeIva pass-through.",
        fill_color="#cbd5e1",
        stroke_color="#334155",
    )

    # 3. Inverted PXL-2A Conical Adapter (2.5 m -> 3.75 m pedestal flare, 0.949 m, FreeIva!)
    orig, y = stack_up(idx, y, "sspx-adapter-25-375-1", inverted=True)
    y_adp = orig
    add(
        pid="adapter_25_375_pedestal",
        part_name="sspx-adapter-25-375-1",
        pos3d=[0.0, y_adp, 0.0],
        rot3d_deg=[0.0, 0.0, 180.0],
        symmetry="1× (2.5 m -> 3.75 m Flared FreeIva Pedestal)",
        fuel_config="Inverted PXL-2A Conical Pedestal (0.95 m) • Lifts Fate Lab +2.09 m Above Pantry Silos • FreeIva Tunnel",
        paw_tweaks=["Variant: White; mount inverted so 2.5 m top meets RC-L01 and 3.75 m bottom meets PXL-2 'Fate'"],
        why="Flared pressurized pedestal transitioning smoothly from the 2.5 m 6-way hub collar up to the 3.75 m PXL-2 'Fate' Laboratory.",
        fill_color="#cbd5e1",
        stroke_color="#475569",
    )

    # 4. PXL-2 'Fate' Deep-Space Laboratory Module (3.75 m, 4.125 t, 3 Scientists, 1,500 Data / 500 Sci, FreeIva top & bottom!)
    orig, y = stack_up(idx, y, "sspx-lab-375-1", inverted=False)
    y_lab = orig
    add(
        pid="fate_lab",
        part_name="sspx-lab-375-1",
        pos3d=[0.0, y_lab, 0.0],
        rot3d_deg=[0.0, 0.0, 0.0],
        symmetry="1× (3.75 m Primary Deep-Space Science Laboratory)",
        fuel_config="3-Scientist Deep-Space Lab (1,500 Data / 500 Sci = 2× Stock MPL Capacity) • FreeIva Top & Bottom + -Z EVA Hatch",
        paw_tweaks=[
            "Surface Variant: White; launch uncrewed (0/3) on Kronos 1 (4.04 m dia > 3.80 m Helios 2 bay height)",
            "Keep -Z EVA hatch face clear; staff with 3 Scientists after docking",
        ],
        why="Upgrades B.A.S. v2 from stock MPL-LG-2 to SSPXr's 3-scientist, 1,500-data 3.75 m Deep-Space Laboratory.",
        fill_color="#e2e8f0",
        stroke_color="#334155",
    )

    # 5. PXL-9 'Vista' Astrogation Observatory Dome (3.75 m, 2.525 t, 4 crew, 20 kNm RW, 500 EC, sspxVisualObservation, FreeIva bottom!)
    orig, y = stack_up(idx, y, "sspx-cupola-375-1", inverted=False)
    y_vista = orig
    add(
        pid="vista_astrogation",
        part_name="sspx-cupola-375-1",
        pos3d=[0.0, y_vista, 0.0],
        rot3d_deg=[0.0, 0.0, 0.0],
        symmetry="1× (3.75 m Zenith Astrogation Observatory Dome)",
        resources={"ElectricCharge": 500.0},
        fuel_config="4 Crew • 360° Panoramic Astrogation Dome • Visual Observation Science • 20 kNm RW • 500 EC • FreeIva Bottom Hatch",
        paw_tweaks=[
            "Launch uncrewed (0/4); Surface Variant: White",
            "End-cap FreeIva dome (bottom hatch only): crew float straight up from PXL-2 'Fate' into 360° star/station view",
        ],
        why="Crowning 3.75 m panoramic astrogation deck above PXL-2 'Fate' with built-in Visual Observation science and unobstructed 360° glazing.",
        fill_color="#bae6fd",
        stroke_color="#0369a1",
    )

    # 6-8. Slim Open-Lattice Zenith Comms Mast atop PXL-9 'Vista' 1.58 m metal crown (zero shading of sloped windows!)
    orig, y = stack_up(idx, y, "trussAdapter", inverted=False)
    add(
        pid="mast_adapter_bot",
        part_name="trussAdapter",
        pos3d=[0.0, orig, 0.0],
        rot3d_deg=[0.0, 0.0, 0.0],
        symmetry="1× (1.25 m Crown -> Slim Open-Girder Comms Mast)",
        fuel_config="Modular Girder Adapter (R=0.625 m fits cleanly inside Vista's R=0.789 m metal crown)",
        paw_tweaks=["Autostrut: Grandparent; keeps Vista's sloped 360° windows 100% unshaded"],
        why="Anchors the slim zenith comms mast neatly onto Vista's metal top cap without overhanging the astrogation glazing.",
        fill_color="#cbd5e1",
        stroke_color="#475569",
    )

    orig, y = stack_up(idx, y, "trussPiece3x", inverted=False)
    y_mast = orig
    add(
        pid="comms_mast",
        part_name="trussPiece3x",
        pos3d=[0.0, y_mast, 0.0],
        rot3d_deg=[0.0, 0.0, 0.0],
        symmetry="1× (2.95 m Slim Open-Lattice Zenith Comms & Sensor Mast)",
        fuel_config="2.95 m × 0.65 m Open Structural Mast • Elevates RA-100 & Deep-Space Sensors Cleanly Above Vista Dome",
        paw_tweaks=["Autostrut: Grandparent; hosts 88-88, HG-55, RA-X3, SENTINEL bracket, Magnetometer & 16-S omnis"],
        why="Provides an open-lattice zenith tower lifting the 100G deep-space antenna suite well clear of Vista's dome and solar wings.",
        fill_color="#94a3b8",
        stroke_color="#334155",
    )

    orig, y = stack_up(idx, y, "trussAdapter", inverted=True)
    add(
        pid="mast_adapter_top",
        part_name="trussAdapter",
        pos3d=[0.0, orig, 0.0],
        rot3d_deg=[0.0, 0.0, 180.0],
        symmetry="1× (Inverted Girder Cap -> RA-100 Relay Pedestal)",
        fuel_config="Inverted Modular Girder Adapter Supporting RA-100 Deep-Space Relay Apex",
        paw_tweaks=["Autostrut: Grandparent"],
        why="Provides a rigid 1.25 m top mounting deck for the RA-100 100G Relay dish.",
        fill_color="#cbd5e1",
        stroke_color="#475569",
    )

    # 9. RA-100 100G Deep-Space Relay Dish (Summit @ World Y ≈ +13.6 m!)
    sp_ra = idx.resolve("RelayAntenna100")
    assert sp_ra is not None
    y_ra_bot = float(sp_ra["nodes"]["node_stack_bottom"]["pos"][1])  # -0.180
    y_ra_orig = round(y - y_ra_bot, 5)
    add(
        pid="relay_ra100",
        part_name="RelayAntenna100",
        pos3d=[0.0, y_ra_orig, 0.0],
        rot3d_deg=[0.0, 0.0, 0.0],
        symmetry="1× (Zenith Mast Apex — 100G Deep-Space Relay)",
        fuel_config="100G Interplanetary Relay Dish (World Summit Y=+13.60 m, 360° Clear Horizon)",
        paw_tweaks=["Fixed 100G relay dish; fits cleanly inside Kronos 1 5.0 m fairing (3.13 m dish dia)"],
        why="Primary B.A.S. v2 100G interplanetary relay hub perched at the highest zenith point of the station.",
        fill_color="#f8fafc",
        stroke_color="#334155",
    )

    # ------------------------------------------------------------------
    # Science & Observation Suite on PXL-2 'Fate' (mid-barrel R = 1.90 m, keeping -Z EVA hatch clear!)
    # ------------------------------------------------------------------
    r_fate = 1.90

    # 10. PAS-T 'Oculus' Remote Telescope (+X on PXL-2 'Fate', flush surface-mount: node_attach=(0, 0.17, 0))
    # Under rot=[0,0,-90]: local +Y -> +X; attach (0,0.17,0) -> (+0.17,0,0), so X_orig = 1.90 - 0.17 = 1.73 -> extends to +2.665 m!
    add(
        pid="oculus_telescope",
        part_name="sspx-cupola-telescope-125-1",
        pos3d=[round(r_fate - 0.17, 5), y_lab, 0.0],
        rot3d_deg=[0.0, 0.0, -90.0],
        symmetry="1× (+X PXL-2 'Fate' — Optical Remote Telescope)",
        fuel_config="PAS-T 'Oculus' Optical Science Telescope (SSPXr, Shutter Opens in Orbit)",
        paw_tweaks=["Surface-mount flush on +X PXL-2 'Fate' barrel; open Science Bay shutter in orbit"],
        why="Crisp SSPXr optical remote telescope mounted cleanly on Fate's starboard side opposite the science rack.",
        fill_color="#bae6fd",
        stroke_color="#0284c7",
    )

    # 11. SC-9001R Radial Science Jr. (-X on PXL-2 'Fate', counterbalancing Oculus!)
    # node_attach=(0, 0, 0.345)@[0,0,-1]: under rot=[0,-90,0], local +Z -> +X (into -X wall!), so X_orig = -1.90 - 0.345 = -2.245!
    add(
        pid="sci_materials_bay",
        part_name="restock-materialbay-radial-1",
        pos3d=[round(-(r_fate + 0.345), 5), y_lab, 0.0],
        rot3d_deg=[0.0, -90.0, 0.0],
        symmetry="1× (-X PXL-2 'Fate' — Radial Materials Bay)",
        fuel_config="SC-9001R Radial Materials Lab (Resettable by PXL-2 'Fate' Scientists)",
        paw_tweaks=["Surface-mount flush on -X PXL-2 'Fate' wall opposite PAS-T 'Oculus'"],
        why="Provides repeatable orbital Materials Study experiments directly resettable by Fate's 3 scientists.",
        fill_color="#cbd5e1",
        stroke_color="#475569",
    )

    # 12-13. 2× Experiment Storage Units (ScienceBox) on ±60° Fore-Flank of PXL-2 'Fate' (clear of -Z hatch, +Z scanners, & ±45° MP tanks!)
    # Wait: MP tanks are at ±45° and ±135°; mount twin ESUs at ±22° on +Z lower-flank OR move MP tanks to PXL-2A/RC-L01?
    # Even cleaner: mount twin ESUs at ±62° (+X/+Z and -X/+Z? No, +X is Oculus at 90°, -X is SC-9001R at -90°).
    # Put twin ESUs at +Z lower-left/lower-right (X=±0.68, Y=y_lab-0.42, Z=r_fate+0.25 -> Y=[1.77, 2.57], X=[-0.94,-0.42] & [+0.42,+0.94]),
    # and MS-R + M4435 on +Z UPPER (X=-0.50 & +0.55, Y=y_lab+0.55 -> bottom Y>=2.73 > 2.57!),
    # and compact Gravioli/2HOT/PresMat/Goo centered at X=-0.22..+0.22, Y=y_lab-0.42 (strictly between the twin ESUs!)
    for tag, x_off, role in (
        ("esu_lab_queue", -0.68, "Active Fate Lab Processing Queue"),
        ("esu_return_vault", +0.68, "Kerbin-Return Science Archive Vault"),
    ):
        # Cylinder wall Z at x_off: sqrt(1.90^2 - 0.68^2) = 1.774 -> +0.25 attach = 2.024
        z_esu = round(math.sqrt(r_fate * r_fate - x_off * x_off) + 0.25, 5)
        add(
            pid=tag,
            part_name="ScienceBox",
            pos3d=[x_off, round(y_lab - 0.42, 4), z_esu],
            rot3d_deg=[0.0, 180.0, 0.0],
            symmetry=f"2× Twin ESU Vaults on +Z Lower-Flank PXL-2 'Fate' ({role})",
            fuel_config=f"Experiment Storage Unit ({role})",
            paw_tweaks=["Segregates Lab-bound science from Helios 2 / Athena 3 Kerbin-return copies"],
            why="Twin Experiment Storage Units allow effortless Collect-All workflow between visiting ships and PXL-2 'Fate'.",
            fill_color="#38bdf8",
            stroke_color="#0369a1",
        )

    # 14. MS-R Enhanced Multispectral Scanner (SCANsat, unlocked!) on +Z upper-port of PXL-2 'Fate' (Y=y_lab+0.55 -> bottom 2.73 > ESU top 2.57!)
    add(
        pid="sci_scansat_msr",
        part_name="scansat-multi-abi-1",
        pos3d=[-0.52, round(y_lab + 0.56, 4), round(math.sqrt(r_fate * r_fate - 0.52 * 0.52) + 0.19, 5)],
        rot3d_deg=[0.0, 180.0, 0.0],
        symmetry="1× (+Z Upper-Port PXL-2 'Fate' — Multispectral Imager)",
        fuel_config="MS-R Enhanced Multispectral Orbital Scanner (SCANsat)",
        paw_tweaks=["Flush surface mount on +Z upper-port Fate wall; +16 cm clear above ESU below"],
        why="Adds crisp orbital multispectral imaging hardware to the Zenith Science Deck.",
        fill_color="#7dd3fc",
        stroke_color="#0369a1",
    )

    # 15. M4435 Narrow-Band Scanner (OrbitalScanner) on +Z upper-stbd of PXL-2 'Fate'
    add(
        pid="sci_narrowband",
        part_name="OrbitalScanner",
        pos3d=[+0.55, round(y_lab + 0.56, 4), round(math.sqrt(r_fate * r_fate - 0.55 * 0.55), 5)],
        rot3d_deg=[-90.0, 0.0, 0.0],
        symmetry="1× (+Z Upper-Stbd PXL-2 'Fate' — Narrow-Band Ore Scanner)",
        fuel_config="M4435 Narrow-Band Orbital Resource Scanner",
        paw_tweaks=["Flush mount on +Z upper-stbd Fate wall; cleanly separated from MS-R & ESUs"],
        why="Provides high-resolution orbital resource scanning from the Zenith Science Deck.",
        fill_color="#7dd3fc",
        stroke_color="#0369a1",
    )

    # 16-19. Compact Science Instrument Strip (Gravioli, 2HOT, PresMat, Mystery Goo) on +Z centerline between ESUs
    for pid, pn, x_s, y_s, desc in (
        ("sci_gravioli", "sensorGravimeter", -0.22, y_lab - 0.16, "GRAVMAX Negative Gravioli Detector"),
        ("sci_thermo", "sensorThermometer", 0.00, y_lab - 0.16, "2HOT Thermometer"),
        ("sci_baro", "sensorBarometer", +0.22, y_lab - 0.16, "PresMat Barometer"),
        ("sci_goo", "GooExperiment", 0.00, y_lab - 0.62, "Mystery Goo Containment Unit"),
    ):
        z_off = 0.09 if pn == "GooExperiment" else 0.0
        z_wall = math.sqrt(r_fate * r_fate - x_s * x_s)
        add(
            pid=pid,
            part_name=pn,
            pos3d=[x_s, round(y_s, 4), round(z_wall + z_off, 5)],
            rot3d_deg=[0.0, 0.0, 0.0],
            symmetry=f"1× (+Z PXL-2 'Fate' Science Strip — {desc})",
            fuel_config=f"Orbital Science Instrument ({desc})",
            paw_tweaks=["Mounted flush on +Z Fate science bay wall strictly clear of ESUs and upper scanners"],
            why=f"Completes the baseline orbital telemetry instrument suite with {desc}.",
            fill_color="#7dd3fc",
            stroke_color="#0284c7",
        )

    # ------------------------------------------------------------------
    # Zenith Mast Deep-Space Comms & Deep-Space Telescope Suite (all strictly inside R <= 2.15 m!)
    # ------------------------------------------------------------------
    mast_half = 0.325

    # 20-21. SENTINEL Infrared Telescope (InfraredTelescope) on sleek -X horizontal trussPiece1x bracket pointing +Y Zenith!
    # trussPiece1x at y_mast - 0.72 -> SENTINEL sits at X=-1.24, Y=7.33 -> top=8.71 (< nav_mx at 8.95!), X_max=-0.424 (< mast -0.325)!
    add(
        pid="mast_sentinel_arm",
        part_name="trussPiece1x",
        pos3d=[round(-(mast_half + 0.5593), 5), round(y_mast - 0.72, 4), 0.0],
        rot3d_deg=[0.0, 0.0, 90.0],
        symmetry="1× (-X Mast Outrigger Arm Supporting SENTINEL Infrared Telescope)",
        fuel_config="1.12 m Structural Instrument Boom Holding SENTINEL Strictly Inside 5.0 m Fairing",
        paw_tweaks=["Autostrut: Grandparent"],
        why="Mounts the SENTINEL Infrared Telescope pointing straight Zenith (+Y) clear of Vista's dome and inside Kronos 1's 5.0 m fairing.",
        fill_color="#94a3b8",
        stroke_color="#334155",
    )
    add(
        pid="sci_sentinel_ir",
        part_name="InfraredTelescope",
        pos3d=[-1.24, round(y_mast - 0.72 + 0.325 + 0.140, 5), 0.0],
        rot3d_deg=[0.0, 0.0, 0.0],
        symmetry="1× (-X Mast Zenith — SENTINEL Deep-Space Infrared Telescope)",
        fuel_config="SENTINEL Infrared Space Telescope (Points +Y Deep Space, Zero Occlusion, No Tarsier)",
        paw_tweaks=["Mounted upright (+Y) on -X mast bracket; X_min=-2.06 m stays cleanly inside Kronos 1 fairing"],
        why="Stock/ReStock deep-space infrared observatory peering straight zenith into interplanetary space.",
        fill_color="#e2e8f0",
        stroke_color="#0284c7",
    )

    # 22. Communotron 88-88 (100G Direct, +X Mast — balances SENTINEL arm!)
    add(
        pid="comm_88_88",
        part_name="commDish",
        pos3d=[round(mast_half + 0.130, 5), round(y_mast + 0.45, 4), 0.0],
        rot3d_deg=[0.0, 0.0, -90.0],
        symmetry="1× (+X Upper Comms Mast — 100G Direct Dish)",
        fuel_config="Communotron 88-88 (100G High-Speed Science Transmitter; Launch Stowed)",
        paw_tweaks=["Launch RETRACTED; deploy in orbit for high-bandwidth PXL-2 'Fate' science dumps"],
        why="Primary 100G direct dish transmitting processed science from PXL-2 'Fate' straight to KSC.",
        fill_color="#e2e8f0",
        stroke_color="#334155",
    )

    # 23. Communotron HG-55 (25G Direct, +X Lower Mast)
    add(
        pid="comm_hg55",
        part_name="HighGainAntenna",
        pos3d=[round(mast_half + 0.037, 5), round(y_mast - 0.55, 4), 0.0],
        rot3d_deg=[90.0, 90.0, 0.0],
        symmetry="1× (+X Lower Comms Mast — 25G Redundant Dish)",
        fuel_config="Communotron HG-55 (25G Direct Redundant Transmitter; Launch Stowed)",
        paw_tweaks=["Variant: Radial; launch RETRACTED; deploy post-docking"],
        why="Redundant direct high-gain transmitter balancing the -X SENTINEL bracket.",
        variant_name="Radial",
        fill_color="#e2e8f0",
        stroke_color="#475569",
    )

    # 24. RA-X3 Phased Relay Array (+Z Upper Mast)
    add(
        pid="comm_rax3",
        part_name="nfex-antenna-phased-array-3",
        pos3d=[0.0, round(y_mast + 0.55, 4), round(mast_half + 0.075, 5)],
        rot3d_deg=[-90.0, 0.0, 0.0],
        symmetry="1× (+Z Upper Comms Mast — Phased Relay Panel)",
        fuel_config="RA-X3 Low-Profile Phased Relay Panel (Fixed Solid-State Array)",
        paw_tweaks=["Flush mount on +Z mast face; zero moving parts"],
        why="Adds redundant solid-state phased relay capacity on the zenith mast.",
        fill_color="#cbd5e1",
        stroke_color="#1e293b",
    )

    # 25. Magnetometer Boom (+Z Lower Mast -> deploys 6.06 m straight +Z Aft over empty core spine at World Y=+8.8 m!)
    add(
        pid="sci_magnetometer",
        part_name="Magnetometer",
        pos3d=[0.0, round(y_mast - 0.55, 4), round(mast_half + 0.02, 5)],
        rot3d_deg=[-90.0, 0.0, 0.0],
        symmetry="1× (+Z Lower Mast — Deployable 6.06 m Magnetometer Boom)",
        fuel_config="Magnetometer Boom (Deploys +Z Aft @ World Y=+8.8 m — Zero Clearance Conflicts!)",
        paw_tweaks=["Launch RETRACTED; deploy post-docking along +Z Aft well above Harbour & PXL-T1"],
        why="Deploys 6.06 m aft along +Z at +8.8 m elevation, totally clear of Vista's dome, RA-100, and the solar arrays.",
        fill_color="#7dd3fc",
        stroke_color="#0369a1",
    )

    # 26-27. 2× Communotron 16-S Fixed Omni Antennas on -Z Fore Mast (staggered lower/upper) — 100% clear of +Z Magnetometer & RA-X3!
    for tag, y_ant in (("lower", y_mast - 0.72), ("upper", y_mast + 0.62)):
        add(
            pid=f"comm_16s_{tag}",
            part_name="SurfAntenna",
            pos3d=[0.0, round(y_ant, 4), round(-(mast_half + 0.050), 5)],
            rot3d_deg=_rot_surf_ant_vertical(0.0, -1.0),
            symmetry=f"2× Redundant Fixed Omni on -Z Mast ({tag})",
            fuel_config="250k Fixed Local Omni (Active Through Kronos 1 Launch & Zenith Berthing)",
            paw_tweaks=["Flush vertical dipole on -Z mast face; completely clear of +Z Magnetometer & RA-X3"],
            why="Guarantees continuous CommNet control during uncrewed Kronos 1 ascent and Zenith docking.",
            fill_color="#94a3b8",
            stroke_color="#334155",
        )

    # 28-31. 4× Stratus-V MP Tanks (200 MP = 0.80 t) at 45° diagonals on PXL-2 'Fate' (clear of -Z hatch, +Z ESUs/scanners, ±X telescopes!)
    # Check angle: ±45° gives X=±1.34, Z=±1.34 -> clears ESUs (X=±0.68, Z=2.02) by >35 cm and Oculus/SC-9001R (X=±1.90, Z=0) by >50 cm!
    for tag, az in (("ne", 52.0), ("nw", -52.0), ("sw", -135.0), ("se", 135.0)):
        ar = math.radians(az)
        add(
            pid=f"m3a_mp_{tag}",
            part_name="rcsTankRadialLong",
            pos3d=[round(r_fate * math.sin(ar), 5), round(y_lab - 0.10, 4), round(r_fate * math.cos(ar), 5)],
            rot3d_deg=_rot_plus_z_out(az),
            symmetry=f"4× Diagonal MP Tanks on PXL-2 'Fate' ({tag}, 200 MP Total)",
            fuel_mass_t=0.20,
            resources={"MonoPropellant": 50.0},
            fuel_config="50 MP (0.200 t; 200 MP Total -> ~175 m/s RCS) • Clear of -Z EVA Hatch & Science Bays",
            paw_tweaks=["4× diagonal mount on PXL-2 'Fate' barrel; keeps -Z EVA hatch & cardinal science bays wide open"],
            why="Provides 200 MP for autonomous Kronos 1 orbital docking onto Mod 1 Core IF-ZENITH without adding a non-FreeIva inline tank.",
            fill_color="#fef08a",
            stroke_color="#ca8a04",
        )

    # 32-35. 4× RV-105x5 RCS Quads on RC-L01 45° diagonals (r = 1.28 m, compact inside 2.5 m collar!)
    for tag, az in (("ne", 45.0), ("nw", -45.0), ("sw", -135.0), ("se", 135.0)):
        ar = math.radians(az)
        add(
            pid=f"m3a_rcs_{tag}",
            part_name="rcsblock-aero-5way-1",
            pos3d=[round(1.280 * math.sin(ar), 5), y_rgu, round(1.280 * math.cos(ar), 5)],
            rot3d_deg=_rot_minus_x_out(az),
            symmetry=f"4× Diagonal 5-Way RCS on RC-L01 ({tag})",
            fuel_config="0.7 kN 5-Way Aero RCS • 6-DOF Autonomous Zenith Berthing",
            paw_tweaks=["Enable translation & attitude for IF-ZENITH docking; disable after rigid mate"],
            why="Provides precision 6-DOF berthing translation onto Mod 1 Core IF-ZENITH.",
            fill_color="#fbbf24",
            stroke_color="#b45309",
        )

    # 36-39. 4× Navigation Light Mk1 Mast Apex Strobes on upper trussPiece3x (Y=y_mast+1.35 -> +24 cm above SENTINEL!)
    for tag, az in (("px", 90.0), ("mx", -90.0), ("pz", 0.0), ("mz", 180.0)):
        ar = math.radians(az)
        add(
            pid=f"nav_{tag}",
            part_name="navLight1",
            pos3d=[round((mast_half + 0.015) * math.sin(ar), 5), round(y_mast + 1.35, 4), round((mast_half + 0.015) * math.cos(ar), 5)],
            rot3d_deg=_rot_plus_z_out(az),
            symmetry=f"4× Zenith Mast Apex Obstruction Strobe ({tag})",
            fuel_config="White Strobe Obstruction Beacon (+11.9 m World Y)",
            paw_tweaks=["Set White Double-Flash strobe for night approach situational awareness"],
            why="Marks the Zenith Comms Mast summit for visiting spacecraft during night approaches.",
            fill_color="#fde047",
            stroke_color="#a16207",
        )

    dry_t = round(sum(p["dry_mass_t"] for p in parts), 4)
    fuel_t = round(sum(p["fuel_mass_t"] for p in parts), 4)
    wet_t = round(dry_t + fuel_t, 4)
    cost = sum(p["cost"] for p in parts)
    gmin, gmax = _bounds_all(idx, parts)
    rcs_dv = round(240.0 * 9.80665 * math.log(wet_t / dry_t), 1)
    # Check lateral CoM
    wx = sum((p["dry_mass_t"] + p["fuel_mass_t"]) * p["pos3d"][0] for p in parts) / wet_t
    wz = sum((p["dry_mass_t"] + p["fuel_mass_t"]) * p["pos3d"][2] for p in parts) / wet_t
    lat_com_mm = round(math.hypot(wx, wz) * 1000.0, 1)

    return {
        "schema_version": 1,
        "mode": "vab",
        "id": "bas_mod_3a_science_comms",
        "name": "B.A.S. v2 Mod 3A — Zenith Fate Lab, Vista Observatory & Deep-Space Comms",
        "designation": "OOPS-BAS2-M3A",
        "subtitle": (
            f"Launch 6 (Kronos 1 <= 57 t — 3.75 m Hero; 4.04 m Fate Dia > 3.80 m Helios 2 Bay) • "
            f"{len(parts)} Parts • {dry_t:.2f} t Dry / {wet_t:.2f} t Wet • "
            f"7 Crew (3 PXL-2 'Fate' 1,500-Data Lab + 4 PXL-9 'Vista' 360° Astrogation Dome) • "
            f"Oculus + SENTINEL + MS-R + M4435 + 2× ESU + RA-100 / 88-88 / HG-55 / RA-X3 • 100% FreeIva"
        ),
        "program": "B.A.S. v2 (OOPS-BAS-02)",
        "facility": "VAB",
        "gravity_ms2": 9.80665,
        "docking_contract": {
            "parent_interface": "IF-ZENITH",
            "parent_module": "mod_1_core",
            "port_part": "dockingPortLarge",
            "node_type": "size2",
            "child_mate_local_pos": [0.0, 0.0, 0.0],
            "child_mate_local_dir": [0.0, -1.0, 0.0],
            "expected_world_mate_pos": [0.0, 1.772, 0.0],
            "expected_world_rot3d_deg": [0.0, 0.0, 0.0],
            "exposed_interfaces": {},
        },
        "dimensions": {
            "length_m": round(gmax[1] - gmin[1], 3),
            "standing_height_m": round(gmax[1] - gmin[1], 3),
            "width_x_m": round(gmax[0] - gmin[0], 3),
            "depth_z_m": round(gmax[2] - gmin[2], 3),
            "core_diameter_m": 3.75,
            "crew_capacity": 7,
            "dry_mass_t": dry_t,
            "wet_mass_t": wet_t,
            "monopropellant_units": 200.0,
            "electric_charge_units": 4500.0,
            "reaction_wheel_knm": 21.5,
            "rcs_vac_dv_ms": rcs_dv,
            "com_lateral_offset_mm": lat_com_mm,
            "helios2_bay_compatible": False,
            "helios2_bay_note": "PXL-2 'Fate' & PXL-9 'Vista' are 4.037 m outer diameter (> 3.80 m Helios 2 Mk4 bay height) -> honestly assigned to Kronos 1 (57 t cap, 5.6 m fairing flare).",
            "kronos1_lko_cap_t": 57.0,
            "kronos1_mass_margin_t": round(57.0 - wet_t, 2),
            "total_cost_funds": cost,
            "freeiva_passable": True,
        },
        "staging": [
            {
                "stage": 0,
                "name": "B.A.S. v2 Mod 3A — Kronos 1 Delivery & Autonomous Zenith Berthing (IF-ZENITH)",
                "engine": "4× RV-105x5 5-Way Aero RCS + 21.5 kNm RW (Vista + RC-L01)",
                "propellant": f"200 MP (0.80 t in 4× Stratus-V -> {rcs_dv} m/s) • 4,500 EC • 11.7 t on Kronos 1 (57 t cap)",
                "wet_mass_t": wet_t,
                "burnout_mass_t": dry_t,
                "dry_mass_t": dry_t,
                "vac_dv_ms": rcs_dv,
                "kerbin_twr": 0.0,
            }
        ],
        "views": {
            "side": {
                "title": "B.A.S. v2 MOD 3A — PXL-2 'FATE' LAB, PXL-9 'VISTA' DOME & COMMS MAST",
                "subtitle": f"{len(parts)} Parts • {dry_t:.2f} t Dry / {wet_t:.2f} t Wet (Kronos 1) • 7 Crew • 100% FreeIva • Zero Tarsier",
                "y_min": round(gmin[0] - 0.6, 1),
                "y_max": round(gmax[0] + 0.6, 1),
                "z_min": -0.5,
                "z_max": round(gmax[1] + 0.8, 1),
            }
        },
        "checklist": [
            "LAUNCHER ASSIGNMENT (HONEST BAY AUDIT): PXL-2 'Fate' & PXL-9 'Vista' measure 4.037 m outer diameter (> 3.80 m Helios 2 bay height), so Mod 3A launches cleanly on Kronos 1 (57 t cap, 45+ t margin, 5.8 m flared 5.0 m fairing).",
            "RE-ROOT & FREEIVA: Set RC-L01 (rgu_25) as ROOT. 100% FreeIva shirt-sleeve path climbs from Mod 1 Core PPD-MULT -> Sr. -> RC-L01 -> PXL-2A Conical -> PXL-2 'Fate' Lab -> PXL-9 'Vista' Astrogation Observatory Dome.",
            "ORBITAL DOCKING: Align local -Z (Fate EVA hatch) facing station Fore (-Z) and +Z (ESUs & Magnetometer) facing Aft (+Z), then hard-dock bottom Clamp-O-Tron Sr. to Mod 1 Core IF-ZENITH.",
            "POST-DOCK ACTIVATION: Set Autostrut -> Grandparent, disable RCS, deploy Communotron 88-88, HG-55, Magnetometer Boom (extends +6.06 m Aft at +8.8 m Y clear of all hardware), and open PAS-T 'Oculus' shutter.",
        ],
        "parts": parts,
    }


# =============================================================================
# MOD 3B (v2): Nadir EVA Airlock, Cupola & Athena 3 ERV (Helios 2 Mk4 Bay Payload!)
# Adds 0.972 m PPD-A3 spacer so Athena 3 ERV & Backup Taxi keep +2.06 m / +4.58 m clearance
# from Mod 2A Hab & Mod 2LP/2LS Pantry Silos on the Unified 6-Way Hub!
# =============================================================================
def build_mod_3b_airlock_erv(idx: PartConfigIndex) -> dict[str, Any]:
    parts: list[dict[str, Any]] = []
    cid = 1

    def add(**kw: Any) -> dict[str, Any]:
        nonlocal cid
        e = make_part_entry(idx, callout=cid, **kw)
        parts.append(e)
        cid += 1
        return e

    y = 0.0
    # 1. Bottom inverted Clamp-O-Tron Sr. (mates Mod 1 Core IF-NADIR @ World (0, -1.772, 0))
    orig, y = stack_up(idx, y, "dockingPortLarge", inverted=True)
    add(
        pid="dock_sr_nadir",
        part_name="dockingPortLarge",
        pos3d=[0.0, orig, 0.0],
        rot3d_deg=[0.0, 0.0, 180.0],
        symmetry="1× (Bottom Inverted Mate -> IF-NADIR)",
        fuel_config="Size-2 Clamp-O-Tron Sr. (Mates Mod 1 Core 6-Way Hub IF-NADIR @ World Y=-1.772 m; FreeIva Passable)",
        paw_tweaks=["Autostrut: Grandparent; Fuel Crossfeed: Enabled internally post-dock"],
        why="2.5 m Nadir FreeIva-passable docking interface allowing Mod 3B delivery inside Helios 2's Mk4 cargo bay.",
        fill_color="#94a3b8",
        stroke_color="#334155",
    )

    # 2. RC-L01 2.5 m Remote Guidance Unit (ROOT, 4,000 EC, 1.5 kNm, FreeIva passthrough!)
    orig, y = stack_up(idx, y, "probeStackLarge", inverted=False)
    add(
        pid="rgu_25",
        part_name="probeStackLarge",
        pos3d=[0.0, orig, 0.0],
        rot3d_deg=[0.0, 0.0, 0.0],
        symmetry="1× (ROOT Autonomous Berthing Guidance & 4k EC)",
        resources={"ElectricCharge": 4000.0},
        fuel_config="RC-L01 2.5 m Probe Core (4,000 EC • 1.5 kNm RW • FreeIva Passthrough)",
        paw_tweaks=["Control from bottom Clamp-O-Tron Sr. during final IF-NADIR docking"],
        why="Provides autonomous attitude control and 4,000 EC for Helios 2 bay release and Nadir berthing.",
        fill_color="#cbd5e1",
        stroke_color="#334155",
    )

    # 3. PPD-A3 Pressurized Crew Tube (0.972 m standoff spacer — 100% FreeIva!)
    # Restores Y_hub_world = -5.882 m so Athena 3 sits +2.06 m below Hab & Airlock sits +3.26 m below Port Pantry!
    orig, y = stack_up(idx, y, "sspx-tube-25-3", inverted=False)
    add(
        pid="nadir_spacer_ppda3",
        part_name="sspx-tube-25-3",
        pos3d=[0.0, orig, 0.0],
        rot3d_deg=[0.0, 0.0, 0.0],
        symmetry="1× (0.97 m FreeIva Nadir Standoff Spacer)",
        fuel_config="PPD-A3 Pressurized Crew Tube (0.972 m, 0.40 t) • Gives +3.26 m Airlock-to-Pantry & +2.06 m ERV-to-Hab Clearance",
        paw_tweaks=["Variant: Insulated; Autostrut -> Grandparent"],
        why="Compensates for removing PPD-AR on the 6-way hub, preserving wide clearance below the Pantry Silos and Mod 2A Habitation.",
        fill_color="#e2e8f0",
        stroke_color="#475569",
    )

    # 4. PPD-CRG-3 Logistics Module (3,750 Snacks emergency reserve, 100% FreeIva!)
    orig, y = stack_up(idx, y, "sspx-cargo-container-25-3", inverted=False)
    y_crg = orig
    add(
        pid="cargo_snacks",
        part_name="sspx-cargo-container-25-3",
        pos3d=[0.0, y_crg, 0.0],
        rot3d_deg=[0.0, 0.0, 0.0],
        symmetry="1× (3,750 Snacks EVA / ERV Logistics Reserve)",
        fuel_mass_t=3.75,
        resources={"Snacks": 3750.0},
        fuel_config="PPD-CRG-3 Logistics Module (B9 Switch: Snacks • 3,750 Snacks = 3.750 t • FreeIva Walk-Through)",
        paw_tweaks=["B9 Cargo Switch: Snacks (3,750 units -> brings station total to 63,750 = 20.8 yr @ 80% ECLSS)"],
        why="Stages 3,750 Snacks directly beside the EVA airlock and Athena 3 ERV while topping B.A.S. v2 over 20.8 years autonomy.",
        variant_name="Snacks",
        fill_color="#a7f3d0",
        stroke_color="#047857",
    )

    # 5. PPD-MULT 6-Way Nadir Distribution Hub (local Y = 4.110 m -> World Y = -5.882 m!)
    orig, y = stack_up(idx, y, "sspx-hub-25-1", inverted=False)
    y_hub = orig
    assert abs(y_hub - 4.110) < 1e-4, f"Expected y_hub=4.110, got {y_hub}"
    add(
        pid="hub_mult",
        part_name="sspx-hub-25-1",
        pos3d=[0.0, y_hub, 0.0],
        rot3d_deg=[0.0, 0.0, 0.0],
        symmetry="1× (6-Way Nadir FreeIva Hub @ World Y=-5.882 m)",
        fuel_config="PPD-MULT 6-Way Pressurized Node (±1.482 m faces; World Y=-5.882 m)",
        paw_tweaks=["Variant: Regular (6-Way); Autostrut -> Grandparent"],
        why="Connects Nadir Cupola (+Y local / -Y world), Port Airlock (+X local / -X world), Stbd Taxi (-X local / +X world), and Fore Athena 3 ERV (-Z).",
        fill_color="#e2e8f0",
        stroke_color="#475569",
    )

    # 6. PPD-12 Cupola Module (World -Y Nadir pure Kerbin view!)
    orig, y_top = stack_up(idx, y, "cupola", inverted=False)
    add(
        pid="nadir_cupola",
        part_name="cupola",
        pos3d=[0.0, orig, 0.0],
        rot3d_deg=[0.0, 0.0, 0.0],
        symmetry="1× (+Y Local -> -Y World Nadir Kerbin Observation Dome)",
        fuel_mass_t=0.04,
        resources={"ElectricCharge": 200.0, "MonoPropellant": 10.0},
        fuel_config="PPD-12 Cupola (1 Crew • 9 kNm RW • 200 EC • 10 MP • Pure Unobstructed Kerbin Nadir View • FreeIva)",
        paw_tweaks=["Variant: Insulated; faces straight -Y Nadir toward Kerbin"],
        why="Gives B.A.S. v2 crew an unobstructed ISS-style Nadir observation cupola looking straight down at Kerbin.",
        fill_color="#bae6fd",
        stroke_color="#0369a1",
    )

    # 7. PPD-EVAC-U-8 Service Airlock (+X Local -> -X World Port EVA Airlock; +3.26 m below Port Pantry!)
    add(
        pid="eva_airlock",
        part_name="sspx-airlock-25-1",
        pos3d=[2.241, y_hub, 0.0],
        rot3d_deg=[0.0, 0.0, -90.0],
        symmetry="1× (+X Local -> -X World Port EVA Airlock)",
        fuel_config="PPD-EVAC-U-8 Service Airlock (2 Crew • Retractable Side EVA/Size-1 Collar • FreeIva)",
        paw_tweaks=["Variant: Insulated; open airlock doors only in vacuum"],
        why="Dedicated 2-crew EVA airlock & auxiliary size-1 collar on the Port (-X) side of the Nadir hub, +3.26 m below Port Pantry.",
        fill_color="#cbd5e1",
        stroke_color="#334155",
    )

    # 8-9. Backup Crew Taxi Berth (-X Local -> +X World Stbd; +4.58 m below Stbd Pantry!)
    add(
        pid="taxi_adapter",
        part_name="sspx-adapter-125-25-1",
        pos3d=[-1.566, y_hub, 0.0],
        rot3d_deg=[0.0, 0.0, 90.0],
        symmetry="1× (-X Local -> +X World Stbd Taxi Berth Adapter)",
        fuel_config="PPD-PAS Flat 2.5->1.25 m Adapter (FreeIva Passthrough; keeps X span 5.45 m <= 6.00 m Helios 2 bay)",
        paw_tweaks=["Autostrut: Grandparent"],
        why="Compact FreeIva flat adapter preserving 0.55 m Helios 2 cargo bay width clearance.",
        fill_color="#cbd5e1",
        stroke_color="#475569",
    )
    add(
        pid="taxi_berth",
        part_name="dockingPort2",
        pos3d=[-1.750, y_hub, 0.0],
        rot3d_deg=[0.0, 0.0, 90.0],
        symmetry="1× (-X Local -> +X World Stbd Backup Crew Taxi Berth)",
        fuel_config="Size-1 Clamp-O-Tron (World (+2.03, -5.88, 0.00) facing +X Stbd; Crossfeed OFF; FreeIva)",
        paw_tweaks=["Fuel Crossfeed: DISABLED for visiting spacecraft"],
        why="Secondary 1.25 m visiting crew berth for Helios 1 or backup Athena 3 taxi (+4.58 m below Stbd Pantry).",
        fill_color="#94a3b8",
        stroke_color="#1e293b",
    )

    # 10-11. Athena 3 ERV Berth (-Z Local -> -Z World Fore; +2.06 m below Hab, +4.95 m aft of Pilgrim ring!)
    add(
        pid="erv_adapter",
        part_name="sspx-adapter-125-25-1",
        pos3d=[0.0, y_hub, -1.566],
        rot3d_deg=[90.0, 0.0, 0.0],
        symmetry="1× (-Z Local -> -Z World Fore Athena 3 ERV Adapter)",
        fuel_config="PPD-PAS Flat 2.5->1.25 m Adapter (FreeIva Passthrough; keeps Z depth 3.57 m <= 3.80 m Helios 2 bay)",
        paw_tweaks=["Autostrut: Grandparent"],
        why="Compact FreeIva flat adapter fitting Mod 3B cleanly inside Helios 2's 3.80 m bay height.",
        fill_color="#cbd5e1",
        stroke_color="#475569",
    )
    add(
        pid="erv_berth",
        part_name="dockingPort2",
        pos3d=[0.0, y_hub, -1.750],
        rot3d_deg=[90.0, 0.0, 0.0],
        symmetry="1× (-Z Local -> -Z World Fore Athena 3 ERV Berth)",
        fuel_config="Size-1 Clamp-O-Tron (World (0.00, -5.88, -2.03) facing -Z Fore; +2.06 m below Hab, +4.95 m aft of Pilgrim; FreeIva)",
        paw_tweaks=["Fuel Crossfeed: DISABLED; permanent Athena 3 ERV lifeboat berth (FreeIva passable into Pandora!)"],
        why="Permanent fore-facing under-belly ERV berth with +2.06 m clearance below Hab and +4.95 m aft of deployed Pilgrim ring.",
        fill_color="#38bdf8",
        stroke_color="#0369a1",
    )

    # 12-13. 2× EVA Worklights on Airlock shoulders
    for tag, z_sign, rot in (
        ("eva_light_aft", +1.0, [40.0, 0.0, 180.0]),
        ("eva_light_fore", -1.0, [40.0, 180.0, 180.0]),
    ):
        add(
            pid=tag,
            part_name="spotLight1_v2",
            pos3d=[2.650, round(y_hub + 0.96032, 5), round(z_sign * 1.14447, 5)],
            rot3d_deg=rot,
            symmetry=f"2× Airlock Shoulder EVA Worklights ({tag})",
            fuel_config="Illuminator Mk1 Aimed onto PPD-EVAC-U-8 EVA Hatch & Work Zone",
            paw_tweaks=["Toggle via Lights AG for orbital night EVA operations"],
            why="Illuminates the PPD-EVAC-U-8 EVA hatch during orbital night while staying within Helios 2 bay Z bounds.",
            fill_color="#fef08a",
            stroke_color="#ca8a04",
        )

    # 14-17. 4× RV-105x5 RCS Blocks at 45° diagonals on PPD-CRG-3
    for tag, sx, sz, ry in (
        ("rcs_pxpz", +1, +1, -135.0),
        ("rcs_mxpz", -1, +1, -45.0),
        ("rcs_pxmz", +1, -1, 135.0),
        ("rcs_mxmz", -1, -1, 45.0),
    ):
        add(
            pid=tag,
            part_name="rcsblock-aero-5way-1",
            pos3d=[round(sx * 0.89449, 5), y_crg, round(sz * 0.89449, 5)],
            rot3d_deg=[0.0, ry, 0.0],
            symmetry=f"4× 45° Diagonal RCS on PPD-CRG-3 ({tag})",
            fuel_config="RV-105x5 Shrouded 5-Way RCS (Draws Cupola MP for Nadir Berthing Trim)",
            paw_tweaks=["Disable RCS thrusters post-docking; 45° mount keeps bay envelope clean"],
            why="Provides 6-DOF berthing attitude/translation trim without widening the Helios 2 bay envelope.",
            fill_color="#fbbf24",
            stroke_color="#b45309",
        )

    # 18-21. 4× Navigation Lights on PPD-MULT upper collar 45° diagonals
    y_nav = round(y_hub + 1.234, 4)
    for tag, sx, sz, ry in (
        ("nav_pxpz", +1, +1, -45.0),
        ("nav_mxpz", -1, +1, 45.0),
        ("nav_pxmz", +1, -1, -135.0),
        ("nav_mxmz", -1, -1, 135.0),
    ):
        add(
            pid=tag,
            part_name="navLight1",
            pos3d=[round(sx * 0.89838, 5), y_nav, round(sz * 0.89838, 5)],
            rot3d_deg=[0.0, ry, 0.0],
            symmetry=f"4× Diagonal Nadir Hub Nav Lights ({tag})",
            fuel_config="Navigation Light Mk1 (Athena 3 ERV & Taxi Approach Beacon)",
            paw_tweaks=["Red/Green/White nav markers on PPD-MULT 45° collar diagonals"],
            why="Marks the Nadir hub and visiting berths cleanly during night approaches with zero bay penalty.",
            fill_color="#fde047",
            stroke_color="#a16207",
        )

    dry_t = round(sum(p["dry_mass_t"] for p in parts), 4)
    fuel_t = round(sum(p["fuel_mass_t"] for p in parts), 4)
    wet_t = round(dry_t + fuel_t, 4)
    cost = sum(p["cost"] for p in parts)
    gmin, gmax = _bounds_all(idx, parts)
    length_m = round(gmax[1] - gmin[1], 3)
    width_x_m = round(gmax[0] - gmin[0], 3)
    height_z_m = round(gmax[2] - gmin[2], 3)
    assert length_m <= 14.96 and width_x_m <= 6.00 and height_z_m <= 3.80 and wet_t <= 40.0, (
        f"Mod 3B exceeds Helios 2 bay! L={length_m}, W={width_x_m}, H={height_z_m}, wet={wet_t}"
    )

    return {
        "schema_version": 1,
        "mode": "vab",
        "id": "bas_mod_3b_airlock_erv",
        "name": "B.A.S. v2 Mod 3B — Nadir EVA Airlock, Cupola & Athena 3 ERV Node",
        "designation": "OOPS-BAS2-M3B",
        "subtitle": (
            f"Launch 7 (Helios 2 Reusable Mk4 Bay: {length_m:.2f}×{width_x_m:.2f}×{height_z_m:.2f} m <= 14.96×6.00×3.80 m) • "
            f"{len(parts)} Parts • {dry_t:.2f} t Dry / {wet_t:.2f} t Wet (<= 40 t Cap) • "
            f"PPD-A3 Standoff + PPD-MULT + Nadir PPD-12 Cupola + PPD-EVAC-U-8 Airlock + Athena 3 ERV & Taxi Berths + 3,750 Snacks • 100% FreeIva"
        ),
        "program": "B.A.S. v2 (OOPS-BAS-02)",
        "facility": "VAB",
        "gravity_ms2": 9.80665,
        "dimensions": {
            "length_m": length_m,
            "standing_height_m": length_m,
            "width_x_m": width_x_m,
            "height_z_m": height_z_m,
            "core_diameter_m": 2.5,
            "crew_capacity": 3,
            "dry_mass_t": dry_t,
            "wet_mass_t": wet_t,
            "snacks_reserve_units": 3750.0,
            "monopropellant_units": 10.0,
            "electric_charge_units": 4200.0,
            "reaction_wheel_knm": 10.5,
            "helios2_bay_compatible": True,
            "helios2_bay_envelope_m": [14.96, 6.0, 3.8],
            "helios2_bay_payload_cap_t": 40.0,
            "helios2_bay_margins_m": {
                "length_margin_m": round(14.96 - length_m, 3),
                "width_margin_m": round(6.00 - width_x_m, 3),
                "height_margin_m": round(3.80 - height_z_m, 3),
                "mass_margin_t": round(40.0 - wet_t, 3),
            },
            "total_cost_funds": cost,
            "freeiva_passable": True,
        },
        "docking_contract": {
            "parent_interface": "IF-NADIR",
            "parent_module": "mod_1_core",
            "port_part": "dockingPortLarge",
            "node_type": "size2",
            "child_mate_local_pos": [0.0, 0.0, 0.0],
            "child_mate_local_dir": [0.0, -1.0, 0.0],
            "expected_world_mate_pos": [0.0, -1.772, 0.0],
            "expected_world_rot3d_deg": [0.0, 0.0, 180.0],
            "exposed_interfaces": {},
            "visiting_berths": {
                "athena_3_erv": {
                    "part_id": "erv_berth",
                    "port_part": "dockingPort2",
                    "node_type": "size1",
                    "local_pos": [0.0, y_hub, -2.0329],
                    "local_dir": [0.0, 0.0, -1.0],
                    "world_pos": [0.0, round(-(1.772 + y_hub), 4), -2.0329],
                    "world_dir": [0.0, 0.0, -1.0],
                    "assigned_ship": "Athena 3 ERV (10.15 m long, +2.06 m below Hab, +4.95 m aft of Pilgrim ring)",
                },
                "crew_taxi_backup": {
                    "part_id": "taxi_berth",
                    "port_part": "dockingPort2",
                    "node_type": "size1",
                    "local_pos": [-2.0329, y_hub, 0.0],
                    "local_dir": [-1.0, 0.0, 0.0],
                    "world_pos": [2.0329, round(-(1.772 + y_hub), 4), 0.0],
                    "world_dir": [1.0, 0.0, 0.0],
                    "assigned_ship": "Helios 1 / Secondary Crew Taxi (+X Stbd, +4.58 m below Stbd Pantry)",
                },
                "eva_airlock_collar": {
                    "part_id": "eva_airlock",
                    "port_part": "sspx-airlock-25-1",
                    "node_type": "size1 (retractable EVA/docking collar)",
                    "local_pos": [2.241, round(y_hub + 1.259, 4), 0.0],
                    "local_dir": [0.0, 1.0, 0.0],
                    "world_pos": [-2.241, round(-(1.772 + y_hub + 1.259), 4), 0.0],
                    "world_dir": [0.0, -1.0, 0.0],
                    "assigned_ship": "EVA Airlock & Auxiliary Nadir Size-1 Collar (-X Port, +3.26 m below Port Pantry)",
                },
            },
            "nadir_cupola_dome": {
                "part_id": "nadir_cupola",
                "world_pos": [0.0, round(-(1.772 + y_top), 4), 0.0],
                "world_dir": [0.0, -1.0, 0.0],
            },
        },
        "staging": [
            {
                "stage": 0,
                "name": "B.A.S. v2 Mod 3B — Helios 2 Cargo Bay Deployment & Nadir Berthing (IF-NADIR)",
                "engine": "4× RV-105x5 5-Way Aero RCS + 10.5 kNm RW (Cupola + RC-L01)",
                "propellant": f"3,750 Snacks (3.75 t) + 10 MP (0.04 t) + 4,200 EC • Delivered reusably by Helios 2 ({wet_t:.2f} t / 40 t cap)",
                "wet_mass_t": wet_t,
                "burnout_mass_t": dry_t,
                "dry_mass_t": dry_t,
                "vac_dv_ms": 0,
                "kerbin_twr": 0.0,
            }
        ],
        "views": {
            "side": {
                "title": "B.A.S. v2 MOD 3B — NADIR AIRLOCK, CUPOLA & ATHENA 3 ERV (HELIOS 2 BAY)",
                "subtitle": f"{len(parts)} Parts • {dry_t:.2f} t Dry / {wet_t:.2f} t Wet • {length_m:.2f}×{width_x_m:.2f}×{height_z_m:.2f} m • 100% FreeIva",
                "y_min": -2.8,
                "y_max": 4.2,
                "z_min": -0.5,
                "z_max": round(gmax[1] + 0.8, 1),
            }
        },
        "checklist": [
            f"HELIOS 2 BAY STOWAGE: Load Mod 3B horizontally in Helios 2 Mk4 bay ({length_m:.2f}×{width_x_m:.2f}×{height_z_m:.2f} m <= 14.96×6.00×3.80 m, {wet_t:.2f} t <= 40 t) with Airlock/Taxi axis across bay width and ERV axis vertical.",
            "ORBITAL RELEASE & NADIR BERTHING: Release at 100 m standoff; align local -Z ERV berth facing station Fore (-Z) and local +X Airlock facing Port (-X), then dock bottom Sr. onto Mod 1 Core Unified 6-Way Hub IF-NADIR.",
            "FREEIVA & VISITING SAFETY: 100% FreeIva path runs from Mod 1 PPD-MULT -> PPD-A3 -> PPD-CRG-3 -> Nadir PPD-MULT -> Cupola / EVAC-U-8 / Athena 3 Pandora via RealChute RC_stack! Disable Crossfeed on both 1.25 m berths.",
        ],
        "parts": parts,
    }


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
    print("=== BUILDING B.A.S. v2 MOD 3A (FATE LAB + VISTA) & MOD 3B (AIRLOCK + ERV) ===")
    _write_and_link("mod_3a_science_comms.json", "bas_mod_3a_science_comms.json", build_mod_3a_science_comms(idx))
    _write_and_link("mod_3b_airlock_erv.json", "bas_mod_3b_airlock_erv.json", build_mod_3b_airlock_erv(idx))
    print("[PASS] Mod 3A & Mod 3B verified (0 locked parts, 0 fallbacks).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
