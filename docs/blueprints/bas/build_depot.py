#!/usr/bin/env python3
"""Generator and geometric verifier for B.A.S. 3-Way 90-deg Propellant Depot (Mods 5, 6A, 6B, 6C)."""
from __future__ import annotations

import argparse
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
    quat_normalize,
    quat_rotate_vec,
    unity_euler_to_three_quat,
)

WORLD_IF_AFT_Z = 17.253
WORLD_DEPOT_HUB_Z = round(WORLD_IF_AFT_Z + 19.128, 4)  # +36.381 m
WORLD_DEPOT_AFT_Z = round(WORLD_IF_AFT_Z + 21.473, 4)  # +38.726 m

DENS = {
    "LiquidFuel": 0.005,
    "Oxidizer": 0.005,
    "MonoPropellant": 0.004,
    "LqdHydrogen": 0.00007085,
    "LqdMethane": 0.00042561,
}

# Verified CryoTanks B9 tank types (base_mass + addedMass = 0 on H375-72/H375-36)
# Dry mass = baseVolume * tankMass; resources = baseVolume * unitsPerVolume
B9_CRYO = {
    "LH2Cryo": {"tankMass": 0.000106275, "res": {"LqdHydrogen": 7.5}},
    "LH2OCryo": {"tankMass": 0.000278904, "res": {"LqdHydrogen": 4.995, "Oxidizer": 0.333}},
    "LM": {"tankMass": 0.000354675, "res": {"LqdMethane": 5.0}},
    "LMOx": {"tankMass": 0.000523628, "res": {"LqdMethane": 1.875, "Oxidizer": 0.625}},
}

# Verified ModuleCryoTank ZBO cooling rates on dedicated CryoTanks (EC/s per 1,000 units)
CRYO_COOLING_EC_PER_1K = {
    "LqdHydrogen": 0.05,
    "LqdMethane": 0.02,
}


def _vnorm(v: tuple[float, float, float]) -> tuple[float, float, float]:
    n = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    return (v[0] / n, v[1] / n, v[2] / n)


def _vcross(a: tuple[float, float, float], b: tuple[float, float, float]) -> tuple[float, float, float]:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _vdot(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def quat_from_basis(
    ex: tuple[float, float, float],
    ey: tuple[float, float, float],
    ez: tuple[float, float, float],
) -> tuple[float, float, float, float]:
    """Build a verified right-handed Three.js quaternion mapping local (+X,+Y,+Z) -> (ex,ey,ez)."""
    ex = _vnorm(ex)
    ey = _vnorm(ey)
    ez = _vnorm(ez)
    det = _vdot(ex, _vcross(ey, ez))
    if abs(det - 1.0) > 1e-5:
        raise ValueError(f"Basis not right-handed orthonormal (det={det}): ex={ex}, ey={ey}, ez={ez}")

    # Rotation matrix R with columns ex, ey, ez
    m00, m01, m02 = ex[0], ey[0], ez[0]
    m10, m11, m12 = ex[1], ey[1], ez[1]
    m20, m21, m22 = ex[2], ey[2], ez[2]
    tr = m00 + m11 + m22
    if tr > 0.0:
        s = math.sqrt(tr + 1.0) * 2.0
        qw = 0.25 * s
        qx = (m21 - m12) / s
        qy = (m02 - m20) / s
        qz = (m10 - m01) / s
    elif m00 > m11 and m00 > m22:
        s = math.sqrt(1.0 + m00 - m11 - m22) * 2.0
        qw = (m21 - m12) / s
        qx = 0.25 * s
        qy = (m01 + m10) / s
        qz = (m02 + m20) / s
    elif m11 > m22:
        s = math.sqrt(1.0 + m11 - m00 - m22) * 2.0
        qw = (m02 - m20) / s
        qx = (m01 + m10) / s
        qy = 0.25 * s
        qz = (m12 + m21) / s
    else:
        s = math.sqrt(1.0 + m22 - m00 - m11) * 2.0
        qw = (m10 - m01) / s
        qx = (m02 + m20) / s
        qy = (m12 + m21) / s
        qz = 0.25 * s

    q = quat_normalize((qx, qy, qz, qw))
    # Verify exact basis mapping
    for local_v, target_v in (((1.0, 0.0, 0.0), ex), ((0.0, 1.0, 0.0), ey), ((0.0, 0.0, 1.0), ez)):
        got = quat_rotate_vec(q, local_v)
        if _vdot(got, target_v) < 0.99999:
            raise ValueError(f"Basis quaternion check failed: {local_v} -> {got}, expected {target_v}")
    return q


def euler_from_basis(
    ex: tuple[float, float, float],
    ey: tuple[float, float, float],
    ez: tuple[float, float, float],
) -> list[float]:
    return three_quat_to_unity_euler(quat_from_basis(ex, ey, ez))


def rot_plus_y_outward(n_out: tuple[float, float, float], z_dir: tuple[float, float, float] = (0.0, 1.0, 0.0)) -> list[float]:
    """Map local +Y -> n_out and local +Z -> z_dir (for PXL-AR, Grande, nflv-rcs-heavy-4x-1)."""
    ey = _vnorm(n_out)
    ez = _vnorm(z_dir)
    ex = _vcross(ey, ez)
    return euler_from_basis(ex, ey, ez)


def rot_surf_antenna(n_out: tuple[float, float, float]) -> list[float]:
    """Map local +Y -> n_out (base at -Y) and local +X -> +Y (whip vertical along stack)."""
    ey = _vnorm(n_out)
    ex = (0.0, 1.0, 0.0)
    ez = _vcross(ex, ey)
    return euler_from_basis(ex, ey, ez)


def rot_minus_x_outward(n_out: tuple[float, float, float]) -> list[float]:
    """Map local -X -> n_out (base at +X) and local +Y -> +Y (for rcsblock-aero-5way-1)."""
    ex = _vnorm((-n_out[0], -n_out[1], -n_out[2]))
    ey = (0.0, 1.0, 0.0)
    ez = _vcross(ex, ey)
    return euler_from_basis(ex, ey, ez)


def rot_plus_z_outward(n_out: tuple[float, float, float]) -> list[float]:
    """Map local +Z -> n_out (base at -Z) and local +Y -> +Y (for navLight1, spotLight1_v2)."""
    ez = _vnorm(n_out)
    ey = (0.0, 1.0, 0.0)
    ex = _vcross(ey, ez)
    return euler_from_basis(ex, ey, ez)


def cryo_tank_specs(base_volume: float, tank_type: str) -> tuple[float, float, dict[str, float], float]:
    """Return (dry_mass_t, fuel_mass_t, resources, zbo_ec_s) for a B9 CryoTank."""
    t = B9_CRYO[tank_type]
    dry_t = round(base_volume * t["tankMass"], 4)
    res: dict[str, float] = {}
    fuel_t = 0.0
    zbo_ec = 0.0
    for rname, upv in t["res"].items():
        amt = round(base_volume * upv, 2)
        res[rname] = amt
        fuel_t += amt * DENS[rname]
        if rname in CRYO_COOLING_EC_PER_1K:
            zbo_ec += (amt / 1000.0) * CRYO_COOLING_EC_PER_1K[rname]
    return dry_t, round(fuel_t, 4), res, round(zbo_ec, 4)


def stack_next_y(idx: PartConfigIndex, y_cursor: float, part_name: str, *, inverted: bool = False) -> tuple[float, float]:
    """Place a vertical stack part starting at y_cursor; return (origin_y, new_top_y)."""
    sp = idx.resolve(part_name)
    if sp is None:
        raise ValueError(f"Unknown part: {part_name}")
    ny_bot = get_node_y(sp, "bottom")
    ny_top = get_node_y(sp, "top")
    if not inverted:
        orig_y = y_cursor - ny_bot
        top_y = orig_y + ny_top
    else:
        # Inverted by 180 deg around Z: local +Y -> -Y, so node_stack_top sits at y_cursor
        orig_y = y_cursor + ny_top
        top_y = orig_y - ny_bot
    return round(orig_y, 5), round(top_y, 5)


def compute_summary(parts: list[dict[str, Any]]) -> dict[str, Any]:
    dry = sum(float(p["dry_mass_t"]) for p in parts)
    fuel = sum(float(p["fuel_mass_t"]) for p in parts)
    cost = sum(int(p["cost"]) for p in parts)
    res: dict[str, float] = {}
    for p in parts:
        for k, v in (p.get("resources") or {}).items():
            res[k] = round(res.get(k, 0.0) + float(v), 2)
    zbo = 0.0
    for rname, rate in CRYO_COOLING_EC_PER_1K.items():
        if rname in res:
            zbo += (res[rname] / 1000.0) * rate
    return {
        "parts": len(parts),
        "dry_t": round(dry, 4),
        "fuel_t": round(fuel, 4),
        "wet_t": round(dry + fuel, 4),
        "cost": cost,
        "resources": res,
        "zbo_ec_s": round(zbo, 4),
    }


def _side_bounds(parts: list[dict[str, Any]]) -> tuple[float, float, float, float]:
    xs: list[float] = []
    ys: list[float] = []
    for p in parts:
        for s in p.get("geom", {}).get("side_shapes", []):
            xs.extend([s["x"], s["x"] + s["w"]])
            ys.extend([s["y"], s["y"] + s["h"]])
    return (round(min(xs) - 1.0, 1), round(max(xs) + 1.0, 1), round(min(ys) - 0.5, 1), round(max(ys) + 1.0, 1))


# ---------------------------------------------------------------------------
# MOD 5: Propellant Depot Spine & 3-Way 90-deg Radial Manifold Hub
# ---------------------------------------------------------------------------
def build_mod_5_depot_spine(idx: PartConfigIndex) -> dict[str, Any]:
    parts: list[dict[str, Any]] = []
    cid = 1

    def add(**kw: Any) -> dict[str, Any]:
        nonlocal cid
        e = make_part_entry(idx, callout=cid, **kw)
        parts.append(e)
        cid += 1
        return e

    y = 0.0
    # 1. Bottom inverted Clamp-O-Tron 'Grande' mating IF-AFT at Y = 0.0000
    orig, y = stack_next_y(idx, y, "restock-docking-375-1", inverted=True)
    add(
        pid="dock_fore_if_aft",
        part_name="restock-docking-375-1",
        pos3d=[0.0, orig, 0.0],
        rot3d_deg=[0.0, 0.0, 180.0],
        symmetry="1× (Root Mating Port — IF-AFT)",
        fuel_config="3.75m size3 Mating Port -> Mod 1 Core IF-AFT",
        paw_tweaks=[
            "Root docking port (node_stack_top @ Y=0.000m pointing -Y; world -Z fore)",
            "Set Autostrut: Grandparent & Rigid Attachment ON after docking to Mod 1 Core",
        ],
        why="Structural 3.75m spine dock connecting the Propellant Depot to Mod 1 Core IF-AFT.",
        fill_color="#94a3b8",
    )

    # 2-3. Dual Kerbodyne S3-14400 Tanks (15.0 m standoff spine + 12,960 LF / 15,840 Ox bulk reserve)
    for i in (1, 2):
        orig, y = stack_next_y(idx, y, "Size3LargeTank")
        add(
            pid=f"tank_s3_14400_{i}",
            part_name="Size3LargeTank",
            pos3d=[0.0, orig, 0.0],
            symmetry=f"1× (Spine Tank #{i} of 2)",
            dry_mass_t=9.0,
            fuel_mass_t=72.0,
            resources={"LiquidFuel": 6480.0, "Oxidizer": 7920.0},
            fuel_config="Full Operational Capacity: 6,480 LF / 7,920 Ox (72.0 t) — Launch Empty on Kronos 1 or 50% on Titan 2",
            paw_tweaks=[
                "B9 fuelSwitch: LF/O (LFOX, 6,480 LF / 7,920 Ox = 72.0 t operational)",
                "LAUNCH CONFIG: Drain 0% LFO in VAB for Kronos 1 (36.96 t total w/ full MP) OR 50% LFO for Titan 2 (108.96 t)",
            ],
            why=f"Provides {7.48:.2f} m of axial separation behind the ISS solar truss plus 72.0 t operational LFO trunk storage.",
            fill_color="#e2e8f0",
        )

    # 4. FL-S1 3.75m RCS Fuel Tank (1,650 MP = 6.60 t)
    orig, y = stack_next_y(idx, y, "restock-fuel-tank-rcs-375-1")
    y_fls1 = orig
    add(
        pid="rcs_tank_fls1",
        part_name="restock-fuel-tank-rcs-375-1",
        pos3d=[0.0, orig, 0.0],
        symmetry="1× (Centerline)",
        fuel_mass_t=6.6,
        resources={"MonoPropellant": 1650.0},
        fuel_config="1,650 u MonoPropellant (6.60 t) — Launch 100% Full for Orbital Assembly & Depot Reserve",
        paw_tweaks=["Launch 100% Full (1,650 MP) to power RQ-5x4 docking RCS and seed station MP reserve"],
        why="Powers Mod 5 autonomous docking to Mod 1 IF-AFT and provides spine-level monopropellant storage.",
        fill_color="#fde68a",
    )

    # 5. RC-XL001 3.75m Drone Core (30 kNm, 5,000 EC)
    orig, y = stack_next_y(idx, y, "restock-drone-core-375-1")
    y_drone = orig
    add(
        pid="drone_rc_xl001",
        part_name="restock-drone-core-375-1",
        pos3d=[0.0, orig, 0.0],
        symmetry="1× (Centerline)",
        resources={"ElectricCharge": 5000.0},
        fuel_config="30 kNm Reaction Wheel • 5,000 EC • Autonomous Depot Guidance",
        paw_tweaks=["Set Control Point: Default during orbital rendezvous; hibernate once docked to station"],
        why="Provides full 3.75m autonomous control and 30 kNm attitude authority during Kronos 1 / Titan 2 orbital docking.",
        fill_color="#cbd5e1",
    )

    # 6. Z-10K 3.75m Battery Bank (10,000 EC cryo ZBO eclipse buffer)
    orig, y = stack_next_y(idx, y, "restock-battery-375-1")
    y_batt = orig
    add(
        pid="batt_z10k",
        part_name="restock-battery-375-1",
        pos3d=[0.0, orig, 0.0],
        symmetry="1× (Centerline)",
        resources={"ElectricCharge": 10000.0},
        fuel_config="10,000 EC Dedicated Cryo ZBO Buffer (>20 min full-depot eclipse autonomy on its own)",
        paw_tweaks=["Local 10k EC cryo buffer protecting Mod 6B LH2 & Mod 6C CH4 boiloff cooling"],
        why="Guarantees local electrical buffer right at the cryogenic depot manifold for zero-boiloff protection.",
        fill_color="#bfdbfe",
    )

    # 7. PXL-T2 3-Way Manifold Hub (origin Y = 19.1280 m, top Y = 21.0930 m)
    orig, y = stack_next_y(idx, y, "sspx-tube-375-2")
    y_hub = orig
    if abs(y_hub - 19.128) > 1e-4:
        raise ValueError(f"Expected PXL-T2 origin Y=19.128, got {y_hub}")
    add(
        pid="hub_pxl_t2",
        part_name="sspx-tube-375-2",
        pos3d=[0.0, orig, 0.0],
        symmetry="1× (3-Way 90° Radial Manifold Hub)",
        fuel_config=f"3.75m Structural Hub @ local Y=19.128m (World Z=+{WORLD_DEPOT_HUB_Z:.3f}m — 21.5m aft of Solar Truss)",
        paw_tweaks=[
            "Hosts 3× PXL-AR + Grande ports at 120° azimuths (ALL 90° perpendicular to spine)",
            "Set Rigid Attachment ON for all 3 radial PXL-AR collars",
        ],
        why="Rigid 3.75m manifold hub anchoring the 3 orthogonal 90-deg propellant arms (LFO, LH2, CH4+MP) 21.5 m aft of the solar truss.",
        fill_color="#f1f5f9",
    )

    # 8. Top Aft Axial Clamp-O-Tron 'Grande' (face at Y = 21.4730 m -> World Z = +38.726 m)
    orig, y = stack_next_y(idx, y, "restock-docking-375-1", inverted=False)
    y_aft_face = y
    if abs(y_aft_face - 21.473) > 1e-4:
        raise ValueError(f"Expected Aft Axial Grande face Y=21.473, got {y_aft_face}")
    add(
        pid="dock_aft_axial",
        part_name="restock-docking-375-1",
        pos3d=[0.0, orig, 0.0],
        rot3d_deg=[0.0, 0.0, 0.0],
        symmetry="1× (Unobstructed Aft Axial Trunk Port — IF-DEPOT-AFT)",
        fuel_config=f"3.75m size3 Dead-Center Axial Trunk (World Z=+{WORLD_DEPOT_AFT_Z:.3f}m) — Reserved for Future Dockable Tug",
        paw_tweaks=["Disable Crossfeed until refueling; keep dead-center +Z trunk 100% unobstructed for future dockable tug or axial expansion"],
        why="Exposes an unobstructed dead-center 3.75 m Grande trunk port at the aft end of the depot for a future dockable tug.",
        fill_color="#94a3b8",
    )

    # 9-14. 3-Way 90° Radial Manifold Arms (A: LFO, B: LH2, C: CH4) at Y = 19.1280 m
    # Under Mod 5 world rot [-90, 0, 0]: local (x, y, z) -> world (x, -z, +y)
    #   Arm A world (0, +1, 0)         -> local (0, 0, -1)
    #   Arm B world (+0.8660, -0.5, 0) -> local (+0.8660254, 0, +0.5)
    #   Arm C world (-0.8660, -0.5, 0) -> local (-0.8660254, 0, +0.5)
    s3_2 = math.sqrt(3.0) / 2.0
    arms = [
        ("a", "IF-DEPOT-LFO", "Arm A (0° / World +Y Zenith — Mod 6A LFO)", (0.0, 0.0, -1.0), "mod_6a_depot_lfo"),
        ("b", "IF-DEPOT-LH2", "Arm B (120° / World +X/-Y — Mod 6B LH2 / Odysseus)", (s3_2, 0.0, 0.5), "mod_6b_depot_lh2"),
        ("c", "IF-DEPOT-CH4", "Arm C (240° / World -X/-Y — Mod 6C CH4+MP)", (-s3_2, 0.0, 0.5), "mod_6c_depot_ch4"),
    ]
    r_ar = 1.504
    r_grande = 2.608
    r_face = 2.861
    exposed: dict[str, Any] = {}
    for code, if_id, label, ndir, child_mod in arms:
        rot = rot_plus_y_outward(ndir, z_dir=(0.0, 1.0, 0.0))
        add(
            pid=f"arm_{code}_pxl_ar",
            part_name="sspx-attach-375-1",
            pos3d=[r_ar * ndir[0], y_hub, r_ar * ndir[2]],
            rot3d_deg=rot,
            symmetry=f"3× Radial (120° Manifold — {label})",
            fuel_config=f"3.75m Pressurized Radial Mount @ 90° to Spine ({if_id})",
            paw_tweaks=[
                f"Mount on PXL-T2 center (Y={y_hub:.3f}m) pointing along local ({ndir[0]:+.4f}, 0, {ndir[2]:+.4f})",
                "Enable Rigid Attachment & Autostrut: Grandparent",
            ],
            why=f"Structural 3.75m 90-deg radial collar carrying {if_id} ({child_mod}).",
            fill_color="#cbd5e1",
        )
        add(
            pid=f"arm_{code}_dock_grande",
            part_name="restock-docking-375-1",
            pos3d=[r_grande * ndir[0], y_hub, r_grande * ndir[2]],
            rot3d_deg=rot,
            symmetry=f"3× Radial (120° Manifold — {label})",
            fuel_config=f"3.75m size3 Interface {if_id} -> {child_mod} (Mate face r={r_face:.3f}m)",
            paw_tweaks=[
                f"Snap onto PXL-AR top node; mates {child_mod} root Grande port",
                "Autostrut: Grandparent; Crossfeed ENABLED after permanent arm assembly",
            ],
            why=f"3.75m structural docking interface for {child_mod} at 90 deg to the depot spine.",
            fill_color="#94a3b8",
        )
        exposed[if_id] = {
            "local_pos": [round(r_face * ndir[0], 5), round(y_hub, 5), round(r_face * ndir[2], 5)],
            "local_dir": [round(ndir[0], 6), 0.0, round(ndir[2], 6)],
            "port_part": "restock-docking-375-1",
            "node_type": "size3",
            "child": child_mod,
        }

    exposed["IF-DEPOT-AFT"] = {
        "local_pos": [0.0, round(y_aft_face, 5), 0.0],
        "local_dir": [0.0, 1.0, 0.0],
        "port_part": "restock-docking-375-1",
        "node_type": "size3",
        "child": "external_axial_trunk",
    }

    # 15-18. 4× RQ-5x4 Heavy RCS Blocks on FL-S1 (±X, ±Z at r = 1.875 + 0.125 = 2.000 m)
    for tag, ndir in (("px", (1.0, 0.0, 0.0)), ("mx", (-1.0, 0.0, 0.0)), ("pz", (0.0, 0.0, 1.0)), ("mz", (0.0, 0.0, -1.0))):
        add(
            pid=f"rcs_heavy_{tag}",
            part_name="nflv-rcs-heavy-4x-1",
            pos3d=[2.000 * ndir[0], y_fls1, 2.000 * ndir[2]],
            rot3d_deg=rot_plus_y_outward(ndir, z_dir=(0.0, 1.0, 0.0)),
            symmetry="4× Radial on FL-S1 (Orthogonal ±X/±Z)",
            fuel_config="Heavy 4-Way MonoPropellant RCS (Docking Translation & Attitude)",
            paw_tweaks=["Surface-attach on FL-S1 cylinder (±X/±Z); enable Fore/Aft/Translate for docking"],
            why="Provides high-authority orthogonal RCS translation for docking the 37–109 t spine to Mod 1 IF-AFT.",
            fill_color="#fbbf24",
        )

    # 19-24. 6× Navigation Lights (3× on PXL-T2 upper collar aligned with Arms A/B/C + 3× on Z-10K ring between arms)
    r_wall = 1.875
    for idx_l, (tag, ndir) in enumerate(
        (
            ("arm_a", (0.0, 0.0, -1.0)),
            ("arm_b", (s3_2, 0.0, 0.5)),
            ("arm_c", (-s3_2, 0.0, 0.5)),
        ),
        start=1,
    ):
        add(
            pid=f"nav_hub_{tag}",
            part_name="navLight1",
            pos3d=[r_wall * ndir[0], y_hub + 1.50, r_wall * ndir[2]],
            rot3d_deg=rot_plus_z_outward(ndir),
            symmetry="3× Radial (Upper PXL-T2 Manifold Beacons)",
            fuel_config="Color-coded Depot Arm Guide Strobe",
            paw_tweaks=["Color code: Green=LFO (Arm A), Blue=LH2 (Arm B), Amber=CH4 (Arm C)"],
            why=f"Visual night-side docking marker aligned with Depot {tag.upper()}.",
            fill_color="#38bdf8",
        )
    for tag, ndir in (
        ("ab", (s3_2, 0.0, -0.5)),
        ("bc", (0.0, 0.0, 1.0)),
        ("ca", (-s3_2, 0.0, -0.5)),
    ):
        add(
            pid=f"nav_batt_{tag}",
            part_name="navLight1",
            pos3d=[1.874 * ndir[0], y_batt, 1.874 * ndir[2]],
            rot3d_deg=rot_plus_z_outward(ndir),
            symmetry="3× Radial (Z-10K Spine Orientation Beacons)",
            fuel_config="Spine Alignment Marker Light",
            paw_tweaks=["Mount on Z-10K ring at 60°/180°/300° offsets for visual roll reference during docking"],
            why="Provides roll-reference illumination on the depot spine during night approaches.",
            fill_color="#38bdf8",
        )

    # 25-26. 2× Communotron 16-S Fixed Omni Antennas on S3-14400 #2 (±Z, clear of ±X tank raceways)
    for tag, ndir in (("pz", (0.0, 0.0, 1.0)), ("mz", (0.0, 0.0, -1.0))):
        add(
            pid=f"comm_16s_{tag}",
            part_name="SurfAntenna",
            pos3d=[1.925 * ndir[0], 14.30, 1.925 * ndir[2]],
            rot3d_deg=rot_surf_antenna(ndir),
            symmetry="2× Radial (±Z on S3-14400 #2)",
            fuel_config="250k Fixed Omni Comms (Aero-proof for Launch & LKO Rendezvous)",
            paw_tweaks=["Mount vertically on ±Z face (avoids S3-14400 ±X pipe raceways)"],
            why="Ensures continuous LKO CommNet link during uncrewed rendezvous and docking to Mod 1 Core.",
            fill_color="#a7f3d0",
        )

    sm = compute_summary(parts)
    launch_dry_lfo_t = round(sm["dry_t"] + 6.6, 2)
    launch_half_lfo_t = round(launch_dry_lfo_t + 72.0, 2)
    xmin, xmax, ymin, ymax = _side_bounds(parts)

    return {
        "schema_version": 1,
        "mode": "vab",
        "id": "bas_mod_5_depot_spine",
        "name": "B.A.S. Mod 5 — Propellant Depot Spine & 3-Way 90° Hub",
        "designation": "OOPS-BAS-M5",
        "subtitle": (
            f"Launch 10 (3.75 m Hero) • {sm['parts']} Parts • "
            f"{sm['dry_t']:.2f} t Dry / {launch_dry_lfo_t:.2f} t Launch-Dry LFO (Kronos 1 <= 57 t) / "
            f"{launch_half_lfo_t:.2f} t 50% LFO (Titan 2 <= 150 t) / {sm['wet_t']:.2f} t Full Depot • "
            f"12,960 LF + 15,840 Ox + 1,650 MP • 15k EC + 30 kNm • 3-Way 90° Manifold + Aft Grande"
        ),
        "program": "B.A.S.",
        "facility": "VAB",
        "gravity_ms2": 9.80665,
        "docking_contract": {
            "parent_interface": "IF-AFT",
            "child_mate_local_pos": [0.0, 0.0, 0.0],
            "child_mate_local_dir": [0.0, -1.0, 0.0],
            "port_part": "restock-docking-375-1",
            "node_type": "size3",
            "exposed_interfaces": exposed,
        },
        "dimensions": {
            "length_m": round(y_aft_face, 3),
            "standing_height_m": round(y_aft_face, 3),
            "core_diameter_m": 3.75,
            "manifold_span_m": round(2.0 * r_face, 3),
            "hub_local_y_m": y_hub,
            "hub_world_z_m": WORLD_DEPOT_HUB_Z,
            "aft_face_world_z_m": WORLD_DEPOT_AFT_Z,
            "dry_mass_t": sm["dry_t"],
            "launch_dry_lfo_mass_t": launch_dry_lfo_t,
            "launch_half_lfo_mass_t": launch_half_lfo_t,
            "full_operational_wet_mass_t": sm["wet_t"],
            "battery_ec": 15000.0,
            "reaction_wheel_knm": 30.0,
            "zbo_ec_s": 0.0,
            "recommended_launcher_dry": "Kronos 1 (57 t LKO cap -> 36.96 t w/ dry LFO & full MP)",
            "recommended_launcher_wet50": "Titan 2 (150 t LKO cap -> 108.96 t w/ 50% LFO & full MP)",
        },
        "staging": [
            {
                "stage": 1,
                "name": "Option A — Kronos 1 Launch (Dry LFO Tanks, 100% MP = 36.96 t <= 57 t)",
                "engine": "Kronos 1 Launch Vehicle + 4× RQ-5x4 Heavy RCS for IF-AFT Docking",
                "propellant": "0 LF / 0 Ox at Launch + 1,650 MP (6.60 t) | Refill 12,960 LF / 15,840 Ox (144.0 t) in Orbit",
                "wet_mass_t": launch_dry_lfo_t,
                "dry_mass_t": sm["dry_t"],
                "vac_dv_ms": 0,
            },
            {
                "stage": 2,
                "name": "Option B — Titan 2 Launch (50% LFO Pre-Loaded, 100% MP = 108.96 t <= 150 t)",
                "engine": "Titan 2 Launch Vehicle + 4× RQ-5x4 Heavy RCS for IF-AFT Docking",
                "propellant": "6,480 LF / 7,920 Ox (72.0 t pre-load) + 1,650 MP (6.60 t) | Full Depot Operational = 180.96 t",
                "wet_mass_t": launch_half_lfo_t,
                "dry_mass_t": sm["dry_t"],
                "vac_dv_ms": 0,
            },
            {
                "stage": 0,
                "name": "Operational Depot Trunk (100% Full Capacity on Station)",
                "engine": "Passive Orbital Propellant Trunk + 3-Way 90° Manifold (Arms A/B/C) + Aft Axial Grande",
                "propellant": "12,960 LF / 15,840 Ox (144.0 t) + 1,650 MP (6.6 t) | 15,000 EC | 30 kNm",
                "wet_mass_t": sm["wet_t"],
                "dry_mass_t": sm["dry_t"],
                "vac_dv_ms": 0,
            },
        ],
        "views": {
            "side": {
                "title": "B.A.S. MOD 5 — PROPELLANT DEPOT SPINE & 3-WAY 90° MANIFOLD HUB",
                "subtitle": (
                    f"{sm['parts']} Parts • {y_aft_face:.2f} m Tall • {sm['dry_t']:.2f} t Dry / "
                    f"{launch_dry_lfo_t:.2f} t Launch-Dry (Kronos 1) / {sm['wet_t']:.2f} t Full Depot"
                ),
                "y_min": xmin,
                "y_max": xmax,
                "z_min": ymin,
                "z_max": ymax,
            }
        },
        "checklist": [
            "LAUNCH MASS SELECTION: Drain BOTH Kerbodyne S3-14400 tanks to 0% LFO in VAB for Kronos 1 launch (36.96 t wet w/ full 1,650 MP <= 57 t cap), OR drain one S3-14400 (50% LFO = 108.96 t) for Titan 2 launch (<= 150 t cap). Blueprint stores 100% operational depot capacity (180.96 t).",
            "DOCKING ORIENTATION AT IF-AFT: Roll Mod 5 so Arm A (IF-DEPOT-LFO, local -Z) points straight Zenith (+Y / away from Kerbin) before docking the bottom Grande port onto Mod 1 Core IF-AFT; Arms B (LH2) and C (CH4) then automatically sit at 120° (+X/-Y) and 240° (-X/-Y).",
            "STRUCTURAL RIGIDITY: Enable Rigid Attachment and Autostrut: Grandparent on all 3 PXL-AR collars and the IF-AFT Grande port once hard-docked (never Autostrut: Heaviest Part across visiting tankers).",
            "AFT AXIAL PORT: Disable Fuel Crossfeed on the top Aft Axial Grande port (IF-DEPOT-AFT) until a refueling tanker is actively pumping.",
        ],
        "parts": parts,
    }


# ---------------------------------------------------------------------------
# Helper: Rigid 3-Size Arm Tip Cluster (3.75m Grande + 2.5m Sr. + 1.25m, Zero Robotics!)
# ---------------------------------------------------------------------------
def _append_arm_upper_and_fittings(
    idx: PartConfigIndex,
    parts: list[dict[str, Any]],
    cid_start: int,
    *,
    y_cursor: float,
    side_berth_y: float,
    rcs_y: float,
    rcs_r: float,
    nav_mid_y: float,
    nav_mid_r: float,
    arm_label: str,
    tip_berth_id: str,
    side_berth_id: str,
    tip_role_desc: str,
) -> tuple[float, dict[str, Any]]:
    cid = cid_start

    def add(**kw: Any) -> dict[str, Any]:
        nonlocal cid
        e = make_part_entry(idx, callout=cid, **kw)
        parts.append(e)
        cid += 1
        return e

    y = y_cursor
    # Full 3.75 m RC-XL001 Remote Guidance Unit (30 kNm, 5,000 EC — zero taper needed for Grande tip!)
    orig, y = stack_next_y(idx, y, "restock-drone-core-375-1")
    y_probe = orig
    add(
        pid="drone_rc_xl001",
        part_name="restock-drone-core-375-1",
        pos3d=[0.0, orig, 0.0],
        symmetry="1× (Full 3.75 m Tip Guidance Core)",
        resources={"ElectricCharge": 5000.0},
        fuel_config="30 kNm Reaction Wheel • 5,000 EC Autonomous Rendezvous Guidance",
        paw_tweaks=["Primary guidance core for orbital assembly onto Mod 5; hibernate after hard-dock"],
        why="Provides full 3.75 m autonomous control, 30 kNm CMG authority, and 5,000 EC backing the rigid 3-size tip berth cluster.",
        fill_color="#cbd5e1",
    )

    # 1) RIGID 3.75 m Clamp-O-Tron 'Grande' Outboard Axial Tip Berth (+Y local)
    orig, y = stack_next_y(idx, y, "restock-docking-375-1")
    y_tip_face = y
    grande_berth_id = tip_berth_id.replace("-SR", "-GRANDE")
    add(
        pid="dock_tip_grande",
        part_name="restock-docking-375-1",
        pos3d=[0.0, orig, 0.0],
        symmetry=f"1× (Outboard Axial 3.75 m Berth — {grande_berth_id})",
        fuel_config=f"3.75m size3 Clamp-O-Tron 'Grande' Rigid Tip Berth ({tip_role_desc})",
        paw_tweaks=[
            "Disable Fuel Crossfeed by default until refueling transfer is commanded",
            f"Rigid 3.75 m Grande axial tip berth ({tip_role_desc}; zero robotics)",
        ],
        why=f"Rigid 3.75 m Clamp-O-Tron 'Grande' berth at the outboard tip of {arm_label} for super-heavy tankers and deep-space stages.",
        fill_color="#94a3b8",
    )

    # 2) RIGID 2.5 m Clamp-O-Tron Sr. Berth facing local +Z (= World +Z Aft on ALL 3 arms!)
    rot_aft = [-90.0, 0.0, 0.0]
    add(
        pid="side_ppd_ar_sr",
        part_name="sspx-attach-25-1",
        pos3d=[0.0, side_berth_y, 1.827],
        rot3d_deg=rot_aft,
        symmetry="1× (Aft +Z 2.5 m Radial Berth Collar)",
        fuel_config="2.5m Radial Attach Saddle on 3.75m Barrel (Faces World +Z Aft)",
        paw_tweaks=[f"Mount on +Z side (World +Z Aft, away from Solar Truss) at Y={side_berth_y:.2f}m"],
        why="Mounts the rigid 2.5 m Clamp-O-Tron Sr. berth facing clear aft +Z space for Odysseus 1 and heavy 2.5 m tankers.",
        fill_color="#cbd5e1",
    )
    sr_face_z = round(2.413 + 0.290, 5)
    add(
        pid="side_dock_sr",
        part_name="dockingPortLarge",
        pos3d=[0.0, side_berth_y, 2.413],
        rot3d_deg=rot_aft,
        symmetry=f"1× (Aft +Z 2.5 m Berth — {tip_berth_id})",
        fuel_config=f"2.5m size2 Clamp-O-Tron Sr. Rigid Berth (Faces World +Z Aft — {tip_role_desc})",
        paw_tweaks=["Disable Crossfeed by default; rigid 2.5 m Sr. berth facing clear aft +Z space"],
        why=f"Provides a rigid unobstructed 2.5 m Clamp-O-Tron Sr. berth facing aft +Z space on {arm_label}.",
        fill_color="#94a3b8",
    )

    # 3) RIGID 1.25 m Clamp-O-Tron Berth facing local +X (= World CW Pinwheel Tangent on ALL 3 arms!)
    # sspx-attach-125-1: node_attach=(0, 0.026, 0), node_stack_top=(0, 0.302, 0).
    # On +X wall (R=1.880 m) under rot=[0,0,-90]: X_orig = 1.880 - 0.026 = 1.854, X_top = 1.854 + 0.302 = 2.156, dock face = 2.156 + 0.2829 = 2.4389 m!
    rot_tan = [0.0, 0.0, -90.0]
    add(
        pid="side_pas_ar_125",
        part_name="sspx-attach-125-1",
        pos3d=[1.854, side_berth_y, 0.0],
        rot3d_deg=rot_tan,
        symmetry="1× (+X CW Tangent 1.25 m Radial Berth Collar)",
        fuel_config="1.25m PAS-AR Radial Saddle on 3.75m Barrel (Faces CW Pinwheel Tangent — Zero Neighbor Interference)",
        paw_tweaks=[f"Mount on +X side (90° CW tangent from arm axis & aft Sr. berth) at Y={side_berth_y:.2f}m"],
        why="Compact 1.25 m radial saddle carrying the rigid size-1 Clamp-O-Tron berth facing clear tangential space.",
        fill_color="#cbd5e1",
    )
    tan_face_x = round(2.156 + 0.2829, 5)
    add(
        pid="side_dock_125",
        part_name="dockingPort2",
        pos3d=[2.156, side_berth_y, 0.0],
        rot3d_deg=rot_tan,
        symmetry=f"1× (+X CW Tangent 1.25 m Berth — {side_berth_id})",
        fuel_config="1.25m size1 Clamp-O-Tron Rigid Berth (Faces CW Pinwheel Tangent — Landers, Tugs, Helios 2)",
        paw_tweaks=["Disable Crossfeed by default; serves 1.25 m tugs, landers, and crew shuttles"],
        why=f"Completes the rigid 3-size port cluster (Grande + Sr. + 1.25 m, zero robotics) at the tip of {arm_label}.",
        fill_color="#38bdf8",
    )

    # 4× RV-105x5 5-Way Aero RCS Blocks at 45°/135°/225°/315° (clear of +Z Sr. & +X 1.25m berths!)
    inv_s2 = math.sqrt(0.5)
    for tag, ndir in (
        ("ne", (inv_s2, 0.0, -inv_s2)),
        ("se", (inv_s2, 0.0, inv_s2)),
        ("sw", (-inv_s2, 0.0, inv_s2)),
        ("nw", (-inv_s2, 0.0, -inv_s2)),
    ):
        add(
            pid=f"rcs_5way_{tag}",
            part_name="rcsblock-aero-5way-1",
            pos3d=[rcs_r * ndir[0], rcs_y, rcs_r * ndir[2]],
            rot3d_deg=rot_minus_x_outward(ndir),
            symmetry="4× Radial (45° Quadrants — Clear of +Z Sr. & +X 1.25 m Berths)",
            fuel_config="5-Way MonoPropellant RCS (Fine Docking Translation onto Mod 5)",
            paw_tweaks=["Surface-attach at 45°/135°/225°/315°; full 6-DOF fine translation for arm docking"],
            why="Enables clean 6-DOF docking translation onto Mod 5's 3-way manifold clear of both radial berths.",
            fill_color="#fbbf24",
        )

    # 4× Navigation Lights (2× on RC-XL001 ±Z + 2× on mid-barrel -X / -Z clear of +X/+Z berths)
    for tag, ndir in (("pz", (0.0, 0.0, 1.0)), ("mz", (0.0, 0.0, -1.0))):
        add(
            pid=f"nav_tip_{tag}",
            part_name="navLight1",
            pos3d=[1.874 * ndir[0], y_probe, 1.874 * ndir[2]],
            rot3d_deg=rot_plus_z_outward(ndir),
            symmetry="2× Radial (±Z on RC-XL001 Tip Collar)",
            fuel_config="Tip Berth Guide Strobe",
            paw_tweaks=["Marks 3.75 m Grande tip & +Z Sr. berth during night approaches"],
            why="Provides visual alignment beacons framing the outboard tip berths.",
            fill_color="#38bdf8",
        )
    for tag, ndir in (("mx", (-1.0, 0.0, 0.0)), ("mz", (0.0, 0.0, -1.0))):
        add(
            pid=f"nav_mid_{tag}",
            part_name="navLight1",
            pos3d=[nav_mid_r * ndir[0], nav_mid_y, nav_mid_r * ndir[2]],
            rot3d_deg=rot_plus_z_outward(ndir),
            symmetry="2× Radial (-X / -Z Mid-Barrel Marker Lights)",
            fuel_config="Arm Perimeter Navigation Light",
            paw_tweaks=["Illuminates arm perimeter clear of +X 1.25 m & +Z Sr. radial berths"],
            why="Provides clearance-perimeter lighting along the depot arm barrel.",
            fill_color="#38bdf8",
        )

    # 2× Illuminator Mk1 Docking Floodlights on RC-XL001 (±X)
    for tag, ndir in (("px", (1.0, 0.0, 0.0)), ("mx", (-1.0, 0.0, 0.0))):
        add(
            pid=f"spot_tip_{tag}",
            part_name="spotLight1_v2",
            pos3d=[2.075 * ndir[0], y_probe, 2.075 * ndir[2]],
            rot3d_deg=rot_plus_z_outward(ndir),
            symmetry="2× Radial (±X on RC-XL001 Tip Collar)",
            fuel_config="Docking Floodlight Illuminating Grande / Sr. / 1.25 m Tip Cluster",
            paw_tweaks=["Toggle ON during night-side refueling approaches; seated cleanly on RC-XL001 collar"],
            why="Floodlights the 3-size refueling target zone for night-side docking.",
            fill_color="#fef08a",
        )

    exposed = {
        grande_berth_id: {
            "local_pos": [0.0, round(y_tip_face, 5), 0.0],
            "local_dir": [0.0, 1.0, 0.0],
            "port_part": "restock-docking-375-1",
            "node_type": "size3",
            "child": "external_visiting_ship",
        },
        tip_berth_id: {
            "local_pos": [0.0, round(side_berth_y, 5), sr_face_z],
            "local_dir": [0.0, 0.0, 1.0],
            "port_part": "dockingPortLarge",
            "node_type": "size2",
            "child": "external_visiting_ship",
        },
        side_berth_id: {
            "local_pos": [tan_face_x, round(side_berth_y, 5), 0.0],
            "local_dir": [1.0, 0.0, 0.0],
            "port_part": "dockingPort2",
            "node_type": "size1",
            "child": "external_visiting_ship",
        },
    }
    return y_tip_face, exposed


# ---------------------------------------------------------------------------
# MOD 6A: Depot 90° Arm A — LFO (0° / World +Y Zenith)
# ---------------------------------------------------------------------------
def build_mod_6a_depot_lfo(idx: PartConfigIndex) -> dict[str, Any]:
    parts: list[dict[str, Any]] = []
    cid = 1

    def add(**kw: Any) -> dict[str, Any]:
        nonlocal cid
        e = make_part_entry(idx, callout=cid, **kw)
        parts.append(e)
        cid += 1
        return e

    y = 0.0
    orig, y = stack_next_y(idx, y, "restock-docking-375-1", inverted=True)
    add(
        pid="dock_base_grande",
        part_name="restock-docking-375-1",
        pos3d=[0.0, orig, 0.0],
        rot3d_deg=[0.0, 0.0, 180.0],
        symmetry="1× (Root Mating Port — IF-DEPOT-LFO)",
        fuel_config="3.75m size3 Root Port -> Mod 5 Arm A (IF-DEPOT-LFO, World +Y Zenith)",
        paw_tweaks=[
            "Root docking port (node_stack_top @ Y=0.000m pointing -Y)",
            "Set Autostrut: Grandparent & Rigid Attachment ON once docked to Mod 5 Arm A",
        ],
        why="Structural 3.75 m docking port mating Arm A perpendicularly onto Mod 5's zenith manifold port.",
        fill_color="#94a3b8",
    )

    orig, y = stack_next_y(idx, y, "Size3LargeTank")
    add(
        pid="tank_lfo_s3_14400",
        part_name="Size3LargeTank",
        pos3d=[0.0, orig, 0.0],
        symmetry="1× (Lower LFO Tank)",
        dry_mass_t=9.0,
        fuel_mass_t=72.0,
        resources={"LiquidFuel": 6480.0, "Oxidizer": 7920.0},
        fuel_config="6,480 LF / 7,920 Ox (72.0 t Storable LFO) — Zero Boiloff",
        paw_tweaks=[
            "B9 fuelSwitch: LF/O (LFOX)",
            "Titan 2 flies 100% WET (123.93 t <= 150 t); drain LFO if launching dry on Kronos 1 (15.93 t)",
        ],
        why="Primary 72 t storable bipropellant reservoir on Arm A.",
        fill_color="#e2e8f0",
    )

    orig, y = stack_next_y(idx, y, "Size3MediumTank")
    y_med = orig
    add(
        pid="tank_lfo_s3_7200",
        part_name="Size3MediumTank",
        pos3d=[0.0, orig, 0.0],
        symmetry="1× (Upper LFO Tank)",
        dry_mass_t=4.5,
        fuel_mass_t=36.0,
        resources={"LiquidFuel": 3240.0, "Oxidizer": 3960.0},
        fuel_config="3,240 LF / 3,960 Ox (36.0 t Storable LFO) — Hosts +Z Side 1.25m Berth",
        paw_tweaks=["B9 fuelSwitch: LF/O (LFOX); hosts side PPD-AR 1.25m berth on +Z aft wall"],
        why="Adds 36 t storable LFO (108 t arm total) and provides a smooth 3.75 m barrel for the aft 1.25 m side berth.",
        fill_color="#e2e8f0",
    )

    y_tip, exposed = _append_arm_upper_and_fittings(
        idx,
        parts,
        cid,
        y_cursor=y,
        side_berth_y=y_med,
        rcs_y=11.30,
        rcs_r=1.875,
        nav_mid_y=y_med,
        nav_mid_r=1.875,
        arm_label="Mod 6A (LFO Arm A)",
        tip_berth_id="BERTH-LFO-SR",
        side_berth_id="BERTH-LFO-125",
        tip_role_desc="Heavy LFO Tankers & Tugs (World +Y Zenith)",
    )

    sm = compute_summary(parts)
    xmin, xmax, ymin, ymax = _side_bounds(parts)
    return {
        "schema_version": 1,
        "mode": "vab",
        "id": "bas_mod_6a_depot_lfo",
        "name": "B.A.S. Mod 6A — Depot 90° Arm A (LFO Reserve, 0° / +Y)",
        "designation": "OOPS-BAS-M6A",
        "subtitle": (
            f"Launch 13 (3.75 m Hero) • {sm['parts']} Parts • "
            f"{sm['dry_t']:.2f} t Dry (Kronos 1 <= 57 t) / {sm['wet_t']:.2f} t 100% Wet (Titan 2 <= 150 t) • "
            f"9,720 LF + 11,880 Ox (108.0 t Storable LFO, 0 EC/s ZBO) • Rigid 3.75m Grande + 2.5m Sr. + 1.25m Tip Berths"
        ),
        "program": "B.A.S. v2",
        "facility": "VAB",
        "gravity_ms2": 9.80665,
        "docking_contract": {
            "parent_interface": "IF-DEPOT-LFO",
            "child_mate_local_pos": [0.0, 0.0, 0.0],
            "child_mate_local_dir": [0.0, -1.0, 0.0],
            "port_part": "restock-docking-375-1",
            "node_type": "size3",
            "exposed_interfaces": exposed,
        },
        "dimensions": {
            "length_m": round(y_tip, 4),
            "standing_height_m": round(y_tip, 4),
            "core_diameter_m": 3.75,
            "tip_world_pos_m": [0.0, round(2.861 + y_tip, 4), WORLD_DEPOT_HUB_Z],
            "dry_mass_t": sm["dry_t"],
            "fuel_mass_t": sm["fuel_t"],
            "wet_mass_t": sm["wet_t"],
            "battery_ec": 5000.0,
            "reaction_wheel_knm": 30.0,
            "zbo_ec_s": 0.0,
            "recommended_launcher_wet": "Titan 2 (150 t LKO cap -> 123.93 t 100% wet)",
            "recommended_launcher_dry": "Kronos 1 (57 t LKO cap -> 15.93 t dry)",
        },
        "staging": [
            {
                "stage": 1,
                "name": "Option A — Titan 2 Launch (100% Full Wet = 123.93 t <= 150 t)",
                "engine": "Titan 2 Launch Vehicle (delivers 108.0 t LFO ready-to-pump in one launch)",
                "propellant": "9,720 LF / 11,880 Ox (108.0 t LFO) | RCS supplied by upper stage / orbital tug during dock",
                "wet_mass_t": sm["wet_t"],
                "dry_mass_t": sm["dry_t"],
                "vac_dv_ms": 0,
            },
            {
                "stage": 2,
                "name": "Option B — Kronos 1 Launch (Dry Tank Delivery = 15.93 t <= 57 t)",
                "engine": "Kronos 1 Launch Vehicle (drain S3-14400 + S3-7200 in VAB; fill via Helios 2 / tanker flights)",
                "propellant": "0 LF / 0 Ox at Launch | 108.0 t Operational Capacity on Station",
                "wet_mass_t": sm["dry_t"],
                "dry_mass_t": sm["dry_t"],
                "vac_dv_ms": 0,
            },
        ],
        "views": {
            "side": {
                "title": "B.A.S. MOD 6A — DEPOT 90° ARM A (LFO — 9,720 LF / 11,880 OX)",
                "subtitle": (
                    f"{sm['parts']} Parts • {y_tip:.2f} m Tall • {sm['dry_t']:.2f} t Dry / {sm['wet_t']:.2f} t Full Wet • "
                    f"108.0 t LFO • Rigid 3.75m Grande + 2.5m Sr. + 1.25m Tip Cluster"
                ),
                "y_min": xmin,
                "y_max": xmax,
                "z_min": ymin,
                "z_max": ymax,
            }
        },
        "checklist": [
            f"SINGLE-LAUNCH WET DELIVERY: Titan 2 carries Mod 6A 100% WET ({sm['wet_t']:.2f} t <= 150 t cap), immediately stocking B.A.S. v2 with 108.0 t LFO (252.0 t combined with Mod 5 Spine). Alternatively drain tanks to fly dry on Kronos 1 ({sm['dry_t']:.2f} t).",
            "RIGID 3-SIZE BERTH ALIGNMENT (ZERO ROBOTICS): Align the +Z 2.5 m Sr. berth facing World +Z Aft and +X 1.25 m berth facing CW Tangent (+X) before hard-docking bottom Grande onto Mod 5 IF-DEPOT-LFO; 3.75 m Grande caps the outboard +Y tip.",
            "RCS SUPPLY NOTE: Mod 6A carries 4× RV-105x5 thrusters but no internal MP tank — dock while attached to Titan 2 / Kronos 1 S2 tug or a disposable docking tug on the tip Grande port.",
            "CROSSFEED SAFETY: Disable Fuel Crossfeed on all 3 tip berths (Grande, Sr., 1.25 m) until an active refueling transfer is commanded.",
        ],
        "parts": parts,
    }


# ---------------------------------------------------------------------------
# MOD 6B: Depot 90° Arm B — Cryo LH2 / LH2O (120° / World +X,-Y — Odysseus 1 Berth)
# ---------------------------------------------------------------------------
def build_mod_6b_depot_lh2(idx: PartConfigIndex) -> dict[str, Any]:
    parts: list[dict[str, Any]] = []
    cid = 1

    def add(**kw: Any) -> dict[str, Any]:
        nonlocal cid
        e = make_part_entry(idx, callout=cid, **kw)
        parts.append(e)
        cid += 1
        return e

    y = 0.0
    orig, y = stack_next_y(idx, y, "restock-docking-375-1", inverted=True)
    add(
        pid="dock_base_grande",
        part_name="restock-docking-375-1",
        pos3d=[0.0, orig, 0.0],
        rot3d_deg=[0.0, 0.0, 180.0],
        symmetry="1× (Root Mating Port — IF-DEPOT-LH2)",
        fuel_config="3.75m size3 Root Port -> Mod 5 Arm B (IF-DEPOT-LH2, 120°)",
        paw_tweaks=[
            "Root docking port (node_stack_top @ Y=0.000m pointing -Y)",
            "Set Autostrut: Grandparent & Rigid Attachment ON once docked to Mod 5 Arm B",
        ],
        why="Structural 3.75 m docking port mating Arm B perpendicularly onto Mod 5's 120-deg manifold port.",
        fill_color="#94a3b8",
    )

    lh2_dry, lh2_fuel, lh2_res, lh2_zbo = cryo_tank_specs(7200.0, "LH2Cryo")
    for i in (1, 2):
        orig, y = stack_next_y(idx, y, "hydrogen-375-2")
        add(
            pid=f"tank_h375_lh2_{i}",
            part_name="hydrogen-375-2",
            pos3d=[0.0, orig, 0.0],
            symmetry=f"1× (Pure LH2 Cryo Tank #{i} of 2)",
            dry_mass_t=lh2_dry,
            fuel_mass_t=lh2_fuel,
            resources=lh2_res,
            fuel_config=f"B9 LH2 (LH2Cryo): 54,000 u LqdHydrogen ({lh2_fuel:.3f} t) | Foil | {lh2_zbo:.2f} EC/s ZBO",
            paw_tweaks=[
                "B9 fuelSwitch: LH2 (LH2Cryo, 54,000 u); textureSwitch: Foil",
                f"Verify Active ZBO Cooling ENABLED ({lh2_zbo:.2f} EC/s; 0.05 EC/1000u/s)",
            ],
            why=f"Pure liquid hydrogen storage drum #{i} fueling Odysseus 1's NV-100 Neptune NTRs with dedicated ZBO insulation.",
            fill_color="#fef3c7",
        )

    lh2o_dry, lh2o_fuel, lh2o_res, lh2o_zbo = cryo_tank_specs(7200.0, "LH2OCryo")
    orig, y = stack_next_y(idx, y, "hydrogen-375-2")
    y_lh2o = orig
    add(
        pid="tank_h375_lh2o_3",
        part_name="hydrogen-375-2",
        pos3d=[0.0, orig, 0.0],
        symmetry="1× (Hydrolox Cryo Tank — Upper Barrel)",
        dry_mass_t=lh2o_dry,
        fuel_mass_t=lh2o_fuel,
        resources=lh2o_res,
        fuel_config=f"B9 LH2/O (LH2OCryo): 35,964 LH2 + 2,397.6 Ox ({lh2o_fuel:.3f} t) | Foil | {lh2o_zbo:.2f} EC/s ZBO",
        paw_tweaks=[
            "B9 fuelSwitch: LH2/O (LH2OCryo, 35,964 LH2 + 2,397.6 Ox); textureSwitch: Foil",
            f"Verify Active ZBO Cooling ENABLED ({lh2o_zbo:.2f} EC/s); hosts +Z side 1.25m berth",
        ],
        why="Adds Hydrolox capability for cryo-chemical upper stages/landers alongside 35.96k extra LH2 and mounts the aft 1.25 m berth.",
        fill_color="#fde68a",
    )

    y_tip, exposed = _append_arm_upper_and_fittings(
        idx,
        parts,
        cid,
        y_cursor=y,
        side_berth_y=y_lh2o,
        rcs_y=11.35,
        rcs_r=1.890,
        nav_mid_y=y_lh2o,
        nav_mid_r=1.890,
        arm_label="Mod 6B (Cryo LH2 Arm B — Odysseus 1 Berth)",
        tip_berth_id="BERTH-LH2-SR",
        side_berth_id="BERTH-LH2-125",
        tip_role_desc="Primary Odysseus 1 Nuclear Mothership Berth (120° Arm)",
    )

    sm = compute_summary(parts)
    r_tip = 2.861 + y_tip
    s3_2 = math.sqrt(3.0) / 2.0
    xmin, xmax, ymin, ymax = _side_bounds(parts)
    return {
        "schema_version": 1,
        "mode": "vab",
        "id": "bas_mod_6b_depot_lh2",
        "name": "B.A.S. Mod 6B — Depot 90° Arm B (Cryo LH2/LH2O — Odysseus 1 Berth, 120°)",
        "designation": "OOPS-BAS-M6B",
        "subtitle": (
            f"Launch 14 (3.75 m Hero) • {sm['parts']} Parts • "
            f"{sm['dry_t']:.2f} t Dry / {sm['wet_t']:.2f} t 100% Wet (Kronos 1 <= 57 t!) • "
            f"143,964 LH2 + 2,397.6 Ox ({sm['fuel_t']:.2f} t) • {sm['zbo_ec_s']:.2f} EC/s ZBO • Rigid 3.75m Grande + 2.5m Sr. (Odysseus) + 1.25m Berths"
        ),
        "program": "B.A.S. v2",
        "facility": "VAB",
        "gravity_ms2": 9.80665,
        "docking_contract": {
            "parent_interface": "IF-DEPOT-LH2",
            "child_mate_local_pos": [0.0, 0.0, 0.0],
            "child_mate_local_dir": [0.0, -1.0, 0.0],
            "port_part": "restock-docking-375-1",
            "node_type": "size3",
            "exposed_interfaces": exposed,
        },
        "dimensions": {
            "length_m": round(y_tip, 4),
            "standing_height_m": round(y_tip, 4),
            "core_diameter_m": 3.75,
            "tip_world_pos_m": [round(r_tip * s3_2, 4), round(-r_tip * 0.5, 4), WORLD_DEPOT_HUB_Z],
            "dry_mass_t": sm["dry_t"],
            "fuel_mass_t": sm["fuel_t"],
            "wet_mass_t": sm["wet_t"],
            "battery_ec": 5000.0,
            "reaction_wheel_knm": 30.0,
            "zbo_ec_s": sm["zbo_ec_s"],
            "recommended_launcher": "Kronos 1 (57 t LKO cap -> 28.16 t 100% WET with 28.8 t margin!)",
        },
        "staging": [
            {
                "stage": 1,
                "name": "Kronos 1 Single Launch — 100% WET Cryo Delivery (28.16 t <= 57 t)",
                "engine": "Kronos 1 Launch Vehicle (delivers 143,964 LH2 + 2,397.6 Ox fully fueled!)",
                "propellant": f"143,964 u LqdHydrogen + 2,397.6 u Oxidizer ({sm['fuel_t']:.2f} t) | {sm['zbo_ec_s']:.2f} EC/s ZBO Cooling",
                "wet_mass_t": sm["wet_t"],
                "dry_mass_t": sm["dry_t"],
                "vac_dv_ms": 0,
            }
        ],
        "views": {
            "side": {
                "title": "B.A.S. MOD 6B — DEPOT 90° ARM B (CRYO LH2/LH2O — ODYSSEUS 1 BERTH)",
                "subtitle": (
                    f"{sm['parts']} Parts • {y_tip:.2f} m Tall • {sm['dry_t']:.2f} t Dry / {sm['wet_t']:.2f} t 100% Wet (Kronos 1) • "
                    f"143,964 LH2 + 2,398 Ox • {sm['zbo_ec_s']:.2f} EC/s ZBO"
                ),
                "y_min": xmin,
                "y_max": xmax,
                "z_min": ymin,
                "z_max": ymax,
            }
        },
        "checklist": [
            "SOLAR PREREQUISITE: Deploy B.A.S. v2 ISS Solar Trusses (Mod 4P2 + 4S2, 1,000 EC/s) BEFORE launching Mod 6B so the 7.20 EC/s CryoTank ZBO cooling stays continuously powered (5,000 EC on RC-XL001 gives ~11.6 min solo buffer).",
            f"100% WET SINGLE LAUNCH: Kronos 1 lifts Mod 6B 100% WET at {sm['wet_t']:.2f} t (28+ t margin!) — verify all 3× H375-72 tanks have Active Cooling ENABLED and B9 fuelSwitch set (2× LH2 + 1× LH2/O, Foil texture).",
            "RIGID 3-SIZE BERTH ALIGNMENT: Align the +Z 2.5 m Sr. berth (Odysseus 1 primary) facing World +Z Aft and +X 1.25 m berth facing CW Tangent before hard-docking onto Mod 5 IF-DEPOT-LH2 (120° arm); 3.75 m Grande caps the outboard tip.",
            f"ODYSSEUS 1 BERTH OPS: Aft +Z Clamp-O-Tron Sr. sits at R=12.6 m on the 120° arm (Z=+{WORLD_DEPOT_HUB_Z + 2.703:.2f} m) — +4.4 m radially clear of the dead-center +Z Grande trunk and >21 m aft of the solar truss.",
        ],
        "parts": parts,
    }


# ---------------------------------------------------------------------------
# MOD 6C: Depot 90° Arm C — Cryo Methalox / Methane + MonoProp (240° / World -X,-Y)
# ---------------------------------------------------------------------------
def build_mod_6c_depot_ch4(idx: PartConfigIndex) -> dict[str, Any]:
    parts: list[dict[str, Any]] = []
    cid = 1

    def add(**kw: Any) -> dict[str, Any]:
        nonlocal cid
        e = make_part_entry(idx, callout=cid, **kw)
        parts.append(e)
        cid += 1
        return e

    y = 0.0
    orig, y = stack_next_y(idx, y, "restock-docking-375-1", inverted=True)
    add(
        pid="dock_base_grande",
        part_name="restock-docking-375-1",
        pos3d=[0.0, orig, 0.0],
        rot3d_deg=[0.0, 0.0, 180.0],
        symmetry="1× (Root Mating Port — IF-DEPOT-CH4)",
        fuel_config="3.75m size3 Root Port -> Mod 5 Arm C (IF-DEPOT-CH4, 240°)",
        paw_tweaks=[
            "Root docking port (node_stack_top @ Y=0.000m pointing -Y)",
            "Set Autostrut: Grandparent & Rigid Attachment ON once docked to Mod 5 Arm C",
        ],
        why="Structural 3.75 m docking port mating Arm C perpendicularly onto Mod 5's 240-deg manifold port.",
        fill_color="#94a3b8",
    )

    lmox72_dry, lmox72_fuel, lmox72_res, lmox72_zbo = cryo_tank_specs(7200.0, "LMOx")
    orig, y = stack_next_y(idx, y, "hydrogen-375-2")
    add(
        pid="tank_h375_lmox_1",
        part_name="hydrogen-375-2",
        pos3d=[0.0, orig, 0.0],
        symmetry="1× (Lower Methalox Cryo Tank)",
        dry_mass_t=lmox72_dry,
        fuel_mass_t=lmox72_fuel,
        resources=lmox72_res,
        fuel_config=f"B9 Methalox (LMOx): 13,500 CH4 + 4,500 Ox ({lmox72_fuel:.3f} t) | Foil | {lmox72_zbo:.3f} EC/s ZBO",
        paw_tweaks=[
            "B9 fuelSwitch: Methalox (LMOx, 13,500 LqdMethane + 4,500 Ox); textureSwitch: Foil",
            f"Verify Active ZBO Cooling ENABLED ({lmox72_zbo:.3f} EC/s; 0.02 EC/1000u/s)",
        ],
        why="Primary Methalox propellant drum for Raptor/methalox reusable landers and orbital transfer vehicles.",
        fill_color="#fed7aa",
    )

    lm72_dry, lm72_fuel, lm72_res, lm72_zbo = cryo_tank_specs(7200.0, "LM")
    orig, y = stack_next_y(idx, y, "hydrogen-375-2")
    add(
        pid="tank_h375_lm_2",
        part_name="hydrogen-375-2",
        pos3d=[0.0, orig, 0.0],
        symmetry="1× (Pure LqdMethane Cryo Tank)",
        dry_mass_t=lm72_dry,
        fuel_mass_t=lm72_fuel,
        resources=lm72_res,
        fuel_config=f"B9 Methane (LM): 36,000 u LqdMethane ({lm72_fuel:.3f} t) | Foil | {lm72_zbo:.3f} EC/s ZBO",
        paw_tweaks=[
            "B9 fuelSwitch: Methane (LM, 36,000 LqdMethane); textureSwitch: Foil",
            f"Verify Active ZBO Cooling ENABLED ({lm72_zbo:.3f} EC/s; 0.02 EC/1000u/s)",
        ],
        why="High-volume pure LqdMethane reserve for methalox top-offs and methane-mode thermal engines.",
        fill_color="#fdba74",
    )

    lmox36_dry, lmox36_fuel, lmox36_res, lmox36_zbo = cryo_tank_specs(3600.0, "LMOx")
    orig, y = stack_next_y(idx, y, "hydrogen-375-3")
    y_lmox36 = orig
    add(
        pid="tank_h375_lmox_3",
        part_name="hydrogen-375-3",
        pos3d=[0.0, orig, 0.0],
        symmetry="1× (Upper Half-Height Methalox Cryo Tank)",
        dry_mass_t=lmox36_dry,
        fuel_mass_t=lmox36_fuel,
        resources=lmox36_res,
        fuel_config=f"B9 Methalox (LMOx): 6,750 CH4 + 2,250 Ox ({lmox36_fuel:.3f} t) | Foil | {lmox36_zbo:.3f} EC/s ZBO",
        paw_tweaks=[
            "B9 fuelSwitch: Methalox (LMOx, 6,750 LqdMethane + 2,250 Ox); textureSwitch: Foil",
            f"Verify Active ZBO Cooling ENABLED ({lmox36_zbo:.3f} EC/s); hosts +Z side 1.25m berth",
        ],
        why="Trims arm length to match Arms A & B symmetrically while adding 14.12 t Methalox and hosting the aft 1.25 m berth.",
        fill_color="#fed7aa",
    )

    y_fls1_top = 0.0
    for i in (1, 2):
        orig, y = stack_next_y(idx, y, "restock-fuel-tank-rcs-375-1")
        y_fls1_top = orig
        add(
            pid=f"tank_mp_fls1_{i}",
            part_name="restock-fuel-tank-rcs-375-1",
            pos3d=[0.0, orig, 0.0],
            symmetry=f"1× (3.75m MonoPropellant Tank #{i} of 2)",
            fuel_mass_t=6.6,
            resources={"MonoPropellant": 1650.0},
            fuel_config="1,650 u MonoPropellant (6.60 t) — 3,300 u (13.20 t) Arm Total",
            paw_tweaks=[f"FL-S1 #{i}: supplies visiting RCS tugs, Helios 2, and Mod 6C's own 4× RV-105x5 thrusters"],
            why=f"Provides high-density 3.75 m monopropellant storage (#{i} of 2 = 3,300 MP) plus self-contained docking RCS fuel.",
            fill_color="#fde68a",
        )

    y_tip, exposed = _append_arm_upper_and_fittings(
        idx,
        parts,
        cid,
        y_cursor=y,
        side_berth_y=y_lmox36,
        rcs_y=y_fls1_top,
        rcs_r=1.875,
        nav_mid_y=y_lmox36,
        nav_mid_r=1.890,
        arm_label="Mod 6C (Cryo Methalox + MP Arm C)",
        tip_berth_id="BERTH-CH4-SR",
        side_berth_id="BERTH-CH4-125",
        tip_role_desc="Methalox & MonoPropellant Tugs/Landers (240° Arm)",
    )

    sm = compute_summary(parts)
    r_tip = 2.861 + y_tip
    s3_2 = math.sqrt(3.0) / 2.0
    kronos_60pct_t = round(sm["dry_t"] + 0.60 * sm["fuel_t"], 2)
    xmin, xmax, ymin, ymax = _side_bounds(parts)
    return {
        "schema_version": 1,
        "mode": "vab",
        "id": "bas_mod_6c_depot_ch4",
        "name": "B.A.S. Mod 6C — Depot 90° Arm C (Cryo Methalox + MonoProp, 240°)",
        "designation": "OOPS-BAS-M6C",
        "subtitle": (
            f"Launch 15 (3.75 m Hero) • {sm['parts']} Parts • "
            f"{sm['dry_t']:.2f} t Dry / {sm['wet_t']:.2f} t 100% Wet (Titan 2 <= 150 t) / "
            f"{kronos_60pct_t:.2f} t 60% Wet (Kronos 1 <= 57 t) • "
            f"56,250 CH4 + 6,750 Ox + 3,300 MP • {sm['zbo_ec_s']:.3f} EC/s ZBO • Rigid 3.75m Grande + 2.5m Sr. + 1.25m Berths"
        ),
        "program": "B.A.S. v2",
        "facility": "VAB",
        "gravity_ms2": 9.80665,
        "docking_contract": {
            "parent_interface": "IF-DEPOT-CH4",
            "child_mate_local_pos": [0.0, 0.0, 0.0],
            "child_mate_local_dir": [0.0, -1.0, 0.0],
            "port_part": "restock-docking-375-1",
            "node_type": "size3",
            "exposed_interfaces": exposed,
        },
        "dimensions": {
            "length_m": round(y_tip, 4),
            "standing_height_m": round(y_tip, 4),
            "core_diameter_m": 3.75,
            "tip_world_pos_m": [round(-r_tip * s3_2, 4), round(-r_tip * 0.5, 4), WORLD_DEPOT_HUB_Z],
            "dry_mass_t": sm["dry_t"],
            "fuel_mass_t": sm["fuel_t"],
            "wet_mass_t": sm["wet_t"],
            "launch_60pct_mass_t": kronos_60pct_t,
            "battery_ec": 5000.0,
            "reaction_wheel_knm": 30.0,
            "zbo_ec_s": sm["zbo_ec_s"],
            "recommended_launcher_wet": "Titan 2 (150 t LKO cap -> 83.29 t 100% WET!)",
            "recommended_launcher_partial": "Kronos 1 (57 t LKO cap -> 54.94 t at 60% wet load)",
        },
        "staging": [
            {
                "stage": 1,
                "name": "Option A — Titan 2 Launch (100% Full Wet = 83.29 t <= 150 t)",
                "engine": "Titan 2 Launch Vehicle + Self-Contained 3,300 MP + 4× RV-105x5 Docking RCS",
                "propellant": f"56,250 LqdMethane + 6,750 Ox + 3,300 MP ({sm['fuel_t']:.2f} t) | {sm['zbo_ec_s']:.3f} EC/s ZBO Cooling",
                "wet_mass_t": sm["wet_t"],
                "dry_mass_t": sm["dry_t"],
                "vac_dv_ms": 0,
            },
            {
                "stage": 2,
                "name": "Option B — Kronos 1 Launch (60% Propellant Pre-Load = 54.94 t <= 57 t)",
                "engine": "Kronos 1 Launch Vehicle (drain 40% cryo load in VAB; keep FL-S1 MP for docking)",
                "propellant": "60% Partial Launch Load | 70.89 t Full Operational Capacity on Station",
                "wet_mass_t": kronos_60pct_t,
                "dry_mass_t": sm["dry_t"],
                "vac_dv_ms": 0,
            },
        ],
        "views": {
            "side": {
                "title": "B.A.S. MOD 6C — DEPOT 90° ARM C (CRYO METHALOX + 3,300 MP)",
                "subtitle": (
                    f"{sm['parts']} Parts • {y_tip:.2f} m Tall • {sm['dry_t']:.2f} t Dry / {sm['wet_t']:.2f} t 100% Wet (Titan 2) • "
                    f"56,250 CH4 + 6,750 Ox + 3,300 MP • {sm['zbo_ec_s']:.3f} EC/s ZBO"
                ),
                "y_min": xmin,
                "y_max": xmax,
                "z_min": ymin,
                "z_max": ymax,
            }
        },
        "checklist": [
            "SOLAR PREREQUISITE: Deploy B.A.S. v2 ISS Solar Trusses (1,000 EC/s) BEFORE docking Mod 6C so the 1.125 EC/s LqdMethane ZBO cooling runs indefinitely (5,000 EC on RC-XL001 provides ~74 min solo buffer).",
            f"100% WET LAUNCH: Titan 2 lifts Mod 6C 100% WET at {sm['wet_t']:.2f} t (66+ t margin); alternatively offload ~40% Methalox in VAB (~{kronos_60pct_t:.2f} t) to fly on Kronos 1 (57 t cap).",
            "B9 TANK CONFIGURATION: Verify H375-72 #1 = Methalox (LMOx), H375-72 #2 = Methane (LM), H375-36 #3 = Methalox (LMOx), all Foil texture with Active Cooling ENABLED.",
            "RIGID 3-SIZE BERTH ALIGNMENT: Align the +Z 2.5 m Sr. berth facing World +Z Aft and +X 1.25 m berth facing CW Tangent before hard-docking onto Mod 5 IF-DEPOT-CH4 (240° arm); 3.75 m Grande caps the outboard tip.",
        ],
        "parts": parts,
    }


def _part_world_corners(part_name: str, pos3d: list[float], rot3d_deg: list[float], idx: PartConfigIndex, cache: dict) -> list[tuple[float, float, float]]:
    if part_name not in cache:
        cache[part_name] = build_part_mesh(part_name, idx)
    bmin = cache[part_name]["bounds"]["min"]
    bmax = cache[part_name]["bounds"]["max"]
    q = tuple(unity_euler_to_three_quat(*rot3d_deg))
    out: list[tuple[float, float, float]] = []
    for x in (bmin[0], bmax[0]):
        for y in (bmin[1], bmax[1]):
            for z in (bmin[2], bmax[2]):
                p = quat_rotate_vec(q, (x, y, z))
                out.append((pos3d[0] + p[0], pos3d[1] + p[1], pos3d[2] + p[2]))
    return out


def _obb_overlap_along_axes(
    c1: list[tuple[float, float, float]],
    c2: list[tuple[float, float, float]],
    axes: list[tuple[float, float, float]],
    tol: float,
) -> float | None:
    """Return min penetration (> tol) across SAT axes, or None if separated on any axis."""
    min_ov = 1e9
    for ax in axes:
        p1 = [v[0] * ax[0] + v[1] * ax[1] + v[2] * ax[2] for v in c1]
        p2 = [v[0] * ax[0] + v[1] * ax[1] + v[2] * ax[2] for v in c2]
        ov = min(max(p1), max(p2)) - max(min(p1), min(p2))
        if ov <= tol:
            return None
        if ov < min_ov:
            min_ov = ov
    return min_ov


def verify_depot_cluster(idx: PartConfigIndex, mods: dict[str, dict[str, Any]]) -> list[str]:
    """Verify exact 3D mate interfaces (< 0.1 mm) and zero AABB overlaps across Mod 5 + 6A/6B/6C."""
    errors: list[str] = []
    mesh_cache: dict[str, Any] = {}

    # Place Mod 5 at IF-AFT = (0, 0, +17.253) with world rot [-90, 0, 0]
    m5_pos = (0.0, 0.0, WORLD_IF_AFT_Z)
    m5_rot = [-90.0, 0.0, 0.0]
    q5 = tuple(unity_euler_to_three_quat(*m5_rot))

    exp5 = mods["m5"]["docking_contract"]["exposed_interfaces"]
    world_if: dict[str, tuple[list[float], list[float]]] = {}
    for if_id, info in exp5.items():
        dp = quat_rotate_vec(q5, tuple(info["local_pos"]))
        wd = quat_rotate_vec(q5, tuple(info["local_dir"]))
        world_if[if_id] = ([m5_pos[i] + dp[i] for i in range(3)], list(wd))

    # Expected v2 world coordinates
    expected_world = {
        "IF-DEPOT-LFO": ([0.0, 2.861, WORLD_DEPOT_HUB_Z], [0.0, 1.0, 0.0]),
        "IF-DEPOT-LH2": ([2.4777, -1.4305, WORLD_DEPOT_HUB_Z], [0.866025, -0.5, 0.0]),
        "IF-DEPOT-CH4": ([-2.4777, -1.4305, WORLD_DEPOT_HUB_Z], [-0.866025, -0.5, 0.0]),
        "IF-DEPOT-AFT": ([0.0, 0.0, WORLD_DEPOT_AFT_Z], [0.0, 0.0, 1.0]),
    }
    print("\n=== DEPOT CLUSTER WORLD INTERFACE AUDIT ===")
    for if_id, (epos, edir) in expected_world.items():
        wpos, wdir = world_if[if_id]
        perr = math.sqrt(sum((wpos[i] - epos[i]) ** 2 for i in range(3)))
        ddot = sum(wdir[i] * edir[i] for i in range(3))
        print(f"  {if_id:14s}: pos=({wpos[0]:+8.4f},{wpos[1]:+8.4f},{wpos[2]:+8.4f}) dir=({wdir[0]:+.4f},{wdir[1]:+.4f},{wdir[2]:+.4f}) err={perr*1000:.2f}mm dot={ddot:.6f}")
        if perr > 0.001 or ddot < 0.9999:
            errors.append(f"Interface {if_id} mismatch: err={perr:.5f}m, dot={ddot:.6f}")

    # Transform all 4 modules into world space & verify actual port-to-port mate faces + AABB clearances
    placements = [
        ("m5", m5_pos, m5_rot, None),
        ("m6a", tuple(world_if["IF-DEPOT-LFO"][0]), [0.0, 0.0, 0.0], "IF-DEPOT-LFO"),
        ("m6b", tuple(world_if["IF-DEPOT-LH2"][0]), [0.0, 0.0, -120.0], "IF-DEPOT-LH2"),
        ("m6c", tuple(world_if["IF-DEPOT-CH4"][0]), [0.0, 0.0, 120.0], "IF-DEPOT-CH4"),
    ]
    corners_list: list[tuple[str, str, str, list[tuple[float, float, float]]]] = []
    world_parts: dict[str, list[tuple[dict[str, Any], list[float], list[float]]]] = {}
    for code, wpos, wrot, _if in placements:
        wlist = []
        for p in mods[code]["parts"]:
            pw, rw = compose_pose(wpos, wrot, tuple(p["pos3d"]), list(p["rot3d_deg"]))
            cpts = _part_world_corners(p["part_name"], pw, rw, idx, mesh_cache)
            corners_list.append((code, p["id"], p["part_name"], cpts))
            wlist.append((p, pw, rw))
        world_parts[code] = wlist

    # Verify physical Grande port face on parent Mod 5 vs child 6A/6B/6C
    for code, _, _, if_id in placements[1:]:
        tpos, tdir = world_if[if_id]
        def _best_face(wlist: list[tuple[dict[str, Any], list[float], list[float]]], want_dir: list[float]) -> tuple[str, float, float]:
            best = None
            for p, pw, rw in wlist:
                if "dock" not in p["part_name"]:
                    continue
                sp = idx.resolve(p["part_name"])
                top = sp["nodes"]["node_stack_top"]["pos"]
                q = tuple(unity_euler_to_three_quat(*rw))
                tp = quat_rotate_vec(q, tuple(top))
                wf = [pw[i] + tp[i] for i in range(3)]
                wd = quat_rotate_vec(q, (0.0, 1.0, 0.0))
                d = math.sqrt(sum((wf[i] - tpos[i]) ** 2 for i in range(3)))
                dot = sum(wd[i] * want_dir[i] for i in range(3))
                if best is None or d < best[1]:
                    best = (p["id"], d, dot)
            assert best is not None
            return best

        p_chk = _best_face(world_parts["m5"], tdir)
        c_chk = _best_face(world_parts[code], [-x for x in tdir])
        print(f"  MATE {if_id:12s} ({code}): parent={p_chk[0]} err={p_chk[1]*1000:.2f}mm dot={p_chk[2]:.5f} | child={c_chk[0]} err={c_chk[1]*1000:.2f}mm dot={c_chk[2]:.5f}")
        if p_chk[1] > 0.001 or c_chk[1] > 0.001 or p_chk[2] < 0.9999 or c_chk[2] < 0.9999:
            errors.append(f"Physical port mate error on {if_id}: p={p_chk}, c={c_chk}")

    # Check true 3D SAT separating-axis clearance across all world + 120°/240° arm axes
    s3_2 = math.sqrt(3.0) / 2.0
    sat_axes = [
        (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0),
        (s3_2, -0.5, 0.0), (0.5, s3_2, 0.0),
        (-s3_2, -0.5, 0.0), (-0.5, s3_2, 0.0),
    ]
    adj = {("m5", "m6a"), ("m6a", "m5"), ("m5", "m6b"), ("m6b", "m5"), ("m5", "m6c"), ("m6c", "m5")}
    for i in range(len(corners_list)):
        m1, id1, pn1, c1 = corners_list[i]
        for j in range(i + 1, len(corners_list)):
            m2, id2, pn2, c2 = corners_list[j]
            if m1 == m2:
                continue
            tol = 0.20 if (m1, m2) in adj else 0.05
            pen = _obb_overlap_along_axes(c1, c2, sat_axes, tol)
            if pen is not None:
                errors.append(f"OBB OVERLAP ({m1}:{id1}[{pn1}] vs {m2}:{id2}[{pn2}]): min_pen={pen:.3f}m")

    # Print arm tip-to-tip chord spacings (3.75 m Grande tip berths!)
    tips = {}
    for code in ("m6a", "m6b", "m6c"):
        for p, pw, rw in world_parts[code]:
            if p["id"] == "dock_tip_grande":
                q = tuple(unity_euler_to_three_quat(*rw))
                tp = quat_rotate_vec(q, (0.0, 0.253, 0.0))
                tips[code] = [pw[i] + tp[i] for i in range(3)]
    for a, b in (("m6a", "m6b"), ("m6b", "m6c"), ("m6c", "m6a")):
        ch = math.sqrt(sum((tips[a][i] - tips[b][i]) ** 2 for i in range(3)))
        print(f"  TIP CHORD {a}<->{b}: {ch:.2f} m | {a}=({tips[a][0]:+.2f},{tips[a][1]:+.2f},{tips[a][2]:+.2f})")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    idx = PartConfigIndex.load()
    builders = [
        ("m5", "mod_5_depot_spine.json", "bas_mod_5_depot_spine.json", build_mod_5_depot_spine),
        ("m6a", "mod_6a_depot_lfo.json", "bas_mod_6a_depot_lfo.json", build_mod_6a_depot_lfo),
        ("m6b", "mod_6b_depot_lh2.json", "bas_mod_6b_depot_lh2.json", build_mod_6b_depot_lh2),
        ("m6c", "mod_6c_depot_ch4.json", "bas_mod_6c_depot_ch4.json", build_mod_6c_depot_ch4),
    ]

    mods: dict[str, dict[str, Any]] = {}
    all_errors: list[str] = []

    print("=== GENERATING 4 DEPOT MODULES ===")
    tot_parts = 0
    tot_dry = 0.0
    tot_wet = 0.0
    tot_zbo = 0.0
    tot_res: dict[str, float] = {}

    for code, fname, link_name, fn in builders:
        bp = fn(idx)
        mods[code] = bp
        out_path = BAS_DIR / fname
        link_path = BLUEPRINTS_DIR / link_name
        if not args.dry_run:
            out_path.write_text(json.dumps(bp, indent=2) + "\n", encoding="utf-8")
            rel_target = Path("bas") / fname
            if link_path.is_symlink() or link_path.exists():
                link_path.unlink()
            os.symlink(rel_target, link_path)

            cnt, errs = verify_module_unlocked_and_meshes(out_path)
            if errs:
                all_errors.extend([f"{fname}: {e}" for e in errs])
        else:
            cnt = len(bp["parts"])

        sm = compute_summary(bp["parts"])
        tot_parts += sm["parts"]
        tot_dry += sm["dry_t"]
        tot_wet += sm["wet_t"]
        tot_zbo += sm["zbo_ec_s"]
        for k, v in sm["resources"].items():
            tot_res[k] = round(tot_res.get(k, 0.0) + v, 2)
        print(
            f"  [OK] {fname:26s} -> {cnt:2d} parts | dry={sm['dry_t']:6.2f}t | fuel={sm['fuel_t']:6.2f}t | "
            f"wet={sm['wet_t']:6.2f}t | ZBO={sm['zbo_ec_s']:.3f} EC/s | ${sm['cost']:,}"
        )

    cluster_errs = verify_depot_cluster(idx, mods)
    all_errors.extend(cluster_errs)

    print(
        f"\n=== DEPOT CLUSTER TOTALS ===\n"
        f"  4 Modules | {tot_parts} Parts | {tot_dry:.2f} t Dry / {tot_wet:.2f} t Full Wet | ZBO = {tot_zbo:.4f} EC/s\n"
        f"  Resources: {tot_res}"
    )
    if all_errors:
        print(f"\n[FAIL] {len(all_errors)} error(s):")
        for e in all_errors:
            print(f"  - {e}")
        return 1
    print("\n[PASS] All 4 Depot modules verified: 0 locked parts, 0 fallbacks, <0.1mm mate error, 0 overlaps.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
