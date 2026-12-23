#!/usr/bin/env python3
"""Rigid-body 3D station stitcher and geometric clearance auditor for B.A.S."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.mu_parser import (
    PartConfigIndex,
    build_part_mesh,
    quat_rotate_vec,
    unity_euler_to_three_quat,
)
from tools.parts import load_save_rd

BAS_DIR = Path(__file__).resolve().parent
BLUEPRINTS_DIR = BAS_DIR.parent
sys.path.insert(0, str(BAS_DIR))
from bas_math import compose_pose, three_quat_to_unity_euler


# Deterministic assembly order & canonical child world orientations (matching spec.md Section 2)
ASSEMBLY_PLAN: list[dict[str, Any]] = [
    {
        "file": "mod_1_core.json",
        "prefix": "m1",
        "label": "Mod 1: Command Core & 6-Way Spine",
        "parent": None,
        "interface": None,
        "world_rot3d_deg": [-90.0, 0.0, 0.0],
    },
    {
        "file": "mod_2a_hab_eclss.json",
        "prefix": "m2a",
        "label": "Mod 2A: 12-Crew Habitation, 80% ECLSS & Pantry Hub",
        "parent": "m1",
        "interface": "IF-FORE",
        "world_rot3d_deg": [90.0, 0.0, 0.0],
    },
    {
        "file": "mod_2lp_snacks_port.json",
        "prefix": "m2lp",
        "label": "Mod 2LP: Port 30,000-Snack Pantry Silo (Helios 2 Bay)",
        "parent": "m2a",
        "interface": "IF-ECLSS-PORT",
        "world_rot3d_deg": [0.0, 0.0, 90.0],
    },
    {
        "file": "mod_2ls_snacks_stbd.json",
        "prefix": "m2ls",
        "label": "Mod 2LS: Stbd 30,000-Snack Pantry Silo (Helios 2 Bay)",
        "parent": "m2a",
        "interface": "IF-ECLSS-STBD",
        "world_rot3d_deg": [0.0, 0.0, -90.0],
    },
    {
        "file": "mod_2b_centrifuge_berth.json",
        "prefix": "m2b",
        "label": "Mod 2B: Spin-G Centrifuge & Helios 2 Terminal",
        "parent": "m2a",
        "interface": "IF-HAB-FORE",
        "world_rot3d_deg": [90.0, 0.0, 0.0],
    },
    {
        "file": "mod_3a_science_comms.json",
        "prefix": "m3a",
        "label": "Mod 3A: Zenith Dual-Lab & Deep-Space Comms Mast",
        "parent": "m1",
        "interface": "IF-ZENITH",
        "world_rot3d_deg": [0.0, 0.0, 0.0],
    },
    {
        "file": "mod_3b_airlock_erv.json",
        "prefix": "m3b",
        "label": "Mod 3B: Nadir EVA Airlock, Cupola & Athena 3 ERV",
        "parent": "m1",
        "interface": "IF-NADIR",
        "world_rot3d_deg": [0.0, 0.0, 180.0],
    },
    {
        "file": "mod_4p1_truss_port_inboard.json",
        "prefix": "m4p1",
        "label": "Mod 4P1: Port Inboard Thermal/CMG/Battery Truss (Helios 2 Bay)",
        "parent": "m1",
        "interface": "IF-PORT",
        "world_rot3d_deg": [0.0, 0.0, 90.0],
    },
    {
        "file": "mod_4p2_truss_port_solar.json",
        "prefix": "m4p2",
        "label": "Mod 4P2: Port Outboard 500 EC/s Solar Truss (Helios 2 Bay)",
        "parent": "m4p1",
        "interface": "IF-PORT-OUTBOARD",
        "world_rot3d_deg": [0.0, 0.0, 90.0],
    },
    {
        "file": "mod_4s1_truss_stbd_inboard.json",
        "prefix": "m4s1",
        "label": "Mod 4S1: Starboard Inboard Thermal/CMG/Battery Truss (Helios 2 Bay)",
        "parent": "m1",
        "interface": "IF-STBD",
        "world_rot3d_deg": [0.0, 0.0, -90.0],
    },
    {
        "file": "mod_4s2_truss_stbd_solar.json",
        "prefix": "m4s2",
        "label": "Mod 4S2: Starboard Outboard 500 EC/s Solar Truss (Helios 2 Bay)",
        "parent": "m4s1",
        "interface": "IF-STBD-OUTBOARD",
        "world_rot3d_deg": [0.0, 0.0, -90.0],
    },
    {
        "file": "mod_5_depot_spine.json",
        "prefix": "m5",
        "label": "Mod 5: Propellant Depot Spine & 3-Way 90-deg Hub",
        "parent": "m1",
        "interface": "IF-AFT",
        "world_rot3d_deg": [-90.0, 0.0, 0.0],
    },
    {
        "file": "mod_6a_depot_lfo.json",
        "prefix": "m6a",
        "label": "Mod 6A: Depot 90-deg Arm A (LFO, +Y / 0 deg)",
        "parent": "m5",
        "interface": "IF-DEPOT-LFO",
        "world_rot3d_deg": [0.0, 0.0, 0.0],
    },
    {
        "file": "mod_6b_depot_lh2.json",
        "prefix": "m6b",
        "label": "Mod 6B: Depot 90-deg Arm B (Cryo LH2/LH2O, 120 deg)",
        "parent": "m5",
        "interface": "IF-DEPOT-LH2",
        "world_rot3d_deg": [0.0, 0.0, -120.0],
    },
    {
        "file": "mod_6c_depot_ch4.json",
        "prefix": "m6c",
        "label": "Mod 6C: Depot 90-deg Arm C (Cryo Methalox + MP, 240 deg)",
        "parent": "m5",
        "interface": "IF-DEPOT-CH4",
        "world_rot3d_deg": [0.0, 0.0, 120.0],
    },
]


def _vdist(a: list[float] | tuple[float, ...], b: list[float] | tuple[float, ...]) -> float:
    return math.sqrt(sum((float(a[i]) - float(b[i])) ** 2 for i in range(3)))


def _vdot(a: list[float] | tuple[float, ...], b: list[float] | tuple[float, ...]) -> float:
    return sum(float(a[i]) * float(b[i]) for i in range(3))


def _obb_overlap_depth(
    p1: dict[str, Any], p2: dict[str, Any], idx: PartConfigIndex, mesh_cache: dict
) -> float:
    """Return exact minimum 3D SAT penetration depth between two oriented bounding boxes (<= 0 means separated)."""
    def _part_obb(p: dict[str, Any]):
        pn = p["part_name"]
        if pn not in mesh_cache:
            mesh_cache[pn] = build_part_mesh(pn, idx)
        bmin = mesh_cache[pn]["bounds"]["min"]
        bmax = mesh_cache[pn]["bounds"]["max"]
        lc = [(bmin[i] + bmax[i]) * 0.5 for i in range(3)]
        he = [(bmax[i] - bmin[i]) * 0.5 for i in range(3)]
        q = tuple(unity_euler_to_three_quat(*p["rot3d_deg"]))
        ax = [
            quat_rotate_vec(q, (1.0, 0.0, 0.0)),
            quat_rotate_vec(q, (0.0, 1.0, 0.0)),
            quat_rotate_vec(q, (0.0, 0.0, 1.0)),
        ]
        dc = quat_rotate_vec(q, (lc[0], lc[1], lc[2]))
        c = [p["pos3d"][i] + dc[i] for i in range(3)]
        return c, ax, he

    c1, a1, e1 = _part_obb(p1)
    c2, a2, e2 = _part_obb(p2)
    t = [c2[i] - c1[i] for i in range(3)]

    axes = list(a1) + list(a2)
    for u in a1:
        for v in a2:
            cr = (
                u[1] * v[2] - u[2] * v[1],
                u[2] * v[0] - u[0] * v[2],
                u[0] * v[1] - u[1] * v[0],
            )
            ln = math.sqrt(cr[0] * cr[0] + cr[1] * cr[1] + cr[2] * cr[2])
            if ln > 1e-6:
                axes.append((cr[0] / ln, cr[1] / ln, cr[2] / ln))

    min_pen = 1e9
    for ax in axes:
        proj_t = abs(_vdot(t, ax))
        r1 = sum(e1[k] * abs(_vdot(a1[k], ax)) for k in range(3))
        r2 = sum(e2[k] * abs(_vdot(a2[k], ax)) for k in range(3))
        pen = (r1 + r2) - proj_t
        if pen <= 0.0:
            return pen
        if pen < min_pen:
            min_pen = pen
    return min_pen


def _world_aabb(part_name: str, pos3d: list[float], rot3d_deg: list[float], idx: PartConfigIndex, mesh_cache: dict) -> tuple[list[float], list[float]]:
    if part_name not in mesh_cache:
        mesh_cache[part_name] = build_part_mesh(part_name, idx)
    mesh = mesh_cache[part_name]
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


def _extract_exposed_world(mod_data: dict[str, Any], mod_pos: tuple[float, float, float], mod_rot: list[float]) -> dict[str, dict[str, Any]]:
    """Transform a module's docking_contract.exposed_interfaces into world coordinates."""
    dc = mod_data.get("docking_contract", {})
    exp = dc.get("exposed_interfaces", {})
    q = tuple(unity_euler_to_three_quat(*mod_rot))
    out: dict[str, dict[str, Any]] = {}
    items = exp.items() if isinstance(exp, dict) else [(e["id"], e) for e in exp]
    for if_id, info in items:
        lpos = info.get("local_pos") or info.get("pos3d") or info.get("local_face_pos")
        ldir = info.get("local_dir") or info.get("dir") or info.get("local_outward_dir")
        dp = quat_rotate_vec(q, (float(lpos[0]), float(lpos[1]), float(lpos[2])))
        wd = quat_rotate_vec(q, (float(ldir[0]), float(ldir[1]), float(ldir[2])))
        wpos = [round(mod_pos[i] + dp[i], 5) for i in range(3)]
        wdir = [round(wd[i], 5) for i in range(3)]
        out[if_id] = {"pos": wpos, "dir": wdir, "raw": info}
    return out


def _find_port_face_world(parts: list[dict[str, Any]], idx: PartConfigIndex, target_pos: list[float], want_dir: list[float]) -> tuple[str, float, float] | None:
    """Verify an actual docking port part in `parts` has its node_stack_top right at target_pos facing want_dir."""
    best = None
    for p in parts:
        sp = idx.resolve(p["part_name"])
        if not sp:
            continue
        if "dock" not in p["part_name"].lower() and "dock" not in sp.get("title", "").lower():
            continue
        nodes = sp.get("nodes", {})
        top = nodes.get("node_stack_top") or nodes.get("node_stack_top01")
        if not top:
            continue
        q = tuple(unity_euler_to_three_quat(*p["rot3d_deg"]))
        tpos = quat_rotate_vec(q, tuple(top["pos"]))
        wface = [p["pos3d"][i] + tpos[i] for i in range(3)]
        wdir = quat_rotate_vec(q, (0.0, 1.0, 0.0))
        dist = _vdist(wface, target_pos)
        dot = _vdot(wdir, want_dir)
        if best is None or dist < best[1]:
            best = (p["id"], dist, dot)
    return best


def main() -> int:
    idx = PartConfigIndex.load()
    unlocked = load_save_rd()["unlocked_nodes"]
    mesh_cache: dict[str, Any] = {}

    mod_transforms: dict[str, tuple[tuple[float, float, float], list[float]]] = {}
    exposed_all: dict[str, dict[str, Any]] = {}
    world_parts_by_mod: dict[str, list[dict[str, Any]]] = {}
    all_parts: list[dict[str, Any]] = []
    mod_summaries: list[dict[str, Any]] = []

    callout = 1
    total_dry = 0.0
    total_fuel = 0.0
    total_cost = 0
    total_res: dict[str, float] = {}
    errors: list[str] = []

    print(f"=== STITCHING B.A.S. ({len(ASSEMBLY_PLAN)} MODULES) ===")
    for entry in ASSEMBLY_PLAN:
        mp = BAS_DIR / entry["file"]
        if not mp.is_file():
            errors.append(f"Missing module file: {mp}")
            continue
        data = json.loads(mp.read_text(encoding="utf-8"))
        prefix = entry["prefix"]
        wrot = list(entry["world_rot3d_deg"])

        if entry["parent"] is None:
            # Core: center PXL-T1 at world (0,0,0) under rot=[-90,0,0]
            # Under rot=[-90,0,0], local (0, y_c, 0) maps to (0, 0, +y_c), so offset is (0, 0, -y_c)
            pxl_t1 = [p for p in data["parts"] if p["part_name"] == "sspx-tube-375-1"]
            y_center = float(pxl_t1[0]["pos3d"][1]) if pxl_t1 else 4.281
            wpos = (0.0, 0.0, -round(y_center, 5))
        else:
            if_id = entry["interface"]
            if if_id not in exposed_all:
                errors.append(f"Parent interface {if_id} not found for {entry['file']} (have: {list(exposed_all.keys())})")
                continue
            iface = exposed_all[if_id]
            wpos = (iface["pos"][0], iface["pos"][1], iface["pos"][2])
            # Verify child local +Y maps cleanly onto parent outward normal
            q_child = tuple(unity_euler_to_three_quat(*wrot))
            child_up = quat_rotate_vec(q_child, (0.0, 1.0, 0.0))
            align = _vdot(child_up, iface["dir"])
            if align < 0.999:
                errors.append(f"Alignment mismatch on {if_id}: child +Y={child_up} vs parent dir={iface['dir']} (dot={align:.4f})")

        mod_transforms[prefix] = (wpos, wrot)
        exp = _extract_exposed_world(data, wpos, wrot)
        for k, v in exp.items():
            exposed_all[k] = v

        mod_parts_world: list[dict[str, Any]] = []
        mdry = 0.0
        mfuel = 0.0
        mcost = 0
        for item in data.get("parts", []):
            pn = item["part_name"]
            sp = idx.resolve(pn)
            if sp is None:
                errors.append(f"{prefix}: unresolved part {pn}")
                continue
            if sp["tech_required"] not in unlocked:
                errors.append(f"{prefix}: LOCKED part {pn} ({sp['tech_required']})")
            if pn not in mesh_cache:
                mesh_cache[pn] = build_part_mesh(sp["name"], idx)
            if mesh_cache[pn].get("fallback"):
                errors.append(f"{prefix}: FALLBACK mesh {pn}")

            pw, rw = compose_pose(wpos, wrot, tuple(item["pos3d"]), list(item.get("rot3d_deg", [0, 0, 0])))
            wmin, wmax = _world_aabb(sp["name"], pw, rw, idx, mesh_cache)

            new_item = dict(item)
            new_item["id"] = f"{prefix}__{item['id']}"
            new_item["callout"] = callout
            callout += 1
            new_item["pos3d"] = pw
            new_item["rot3d_deg"] = rw
            new_item["z_com_m"] = round(pw[1], 4)
            new_item["geom"] = {
                "side_shapes": [
                    {
                        "type": "rect",
                        "x": round(wmin[0], 3),
                        "y": round(wmin[1], 3),
                        "w": round(wmax[0] - wmin[0], 3),
                        "h": round(wmax[1] - wmin[1], 3),
                        "fill": (item.get("geom", {}).get("side_shapes") or [{}])[0].get("fill", "#cbd5e1"),
                        "stroke": (item.get("geom", {}).get("side_shapes") or [{}])[0].get("stroke", "#475569"),
                        "stroke_width": 1.0,
                    }
                ]
            }
            new_item["paw_tweaks"] = [f"[{entry['label']}]"] + list(item.get("paw_tweaks", []))
            mod_parts_world.append(new_item)
            all_parts.append(new_item)

            mdry += float(item.get("dry_mass_t", 0.0))
            mfuel += float(item.get("fuel_mass_t", 0.0))
            mcost += int(item.get("cost", 0))
            for rk, rv in (item.get("resources") or {}).items():
                total_res[rk] = total_res.get(rk, 0.0) + float(rv)

        world_parts_by_mod[prefix] = mod_parts_world
        total_dry += mdry
        total_fuel += mfuel
        total_cost += mcost

        # Verify actual physical port-to-port mate precision!
        mate_msg = "ROOT"
        if entry["parent"] is not None:
            iface = exposed_all[entry["interface"]]
            p_chk = _find_port_face_world(world_parts_by_mod[entry["parent"]], idx, iface["pos"], iface["dir"])
            neg_dir = [-d for d in iface["dir"]]
            c_chk = _find_port_face_world(mod_parts_world, idx, iface["pos"], neg_dir)
            if p_chk and c_chk:
                mate_msg = f"{entry['interface']} @ {iface['pos']} | parent_err={p_chk[1]*1000:.1f}mm (dot={p_chk[2]:.4f}) | child_err={c_chk[1]*1000:.1f}mm (dot={c_chk[2]:.4f})"
                if p_chk[1] > 0.005 or c_chk[1] > 0.005 or p_chk[2] < 0.999 or c_chk[2] < 0.999:
                    errors.append(f"Port mate tolerance exceeded on {entry['interface']}: {mate_msg}")
            else:
                errors.append(f"Could not find mating docking ports on {entry['interface']}")

        mod_summaries.append(
            {
                "prefix": prefix,
                "label": entry["label"],
                "parts": len(mod_parts_world),
                "dry_t": round(mdry, 2),
                "wet_t": round(mdry + mfuel, 2),
                "cost": mcost,
            }
        )
        print(f"  [OK] {prefix:4s} ({len(mod_parts_world):2d} parts, {mdry:5.2f}/{mdry+mfuel:6.2f} t) -> {mate_msg}")

    # Compute overall bounding box & inter-module clearance audit (exact 3D SAT/OBB!)
    gmin = [1e9, 1e9, 1e9]
    gmax = [-1e9, -1e9, -1e9]
    part_aabbs: list[tuple[str, str, str, list[float], list[float], dict[str, Any]]] = []
    for prefix, plist in world_parts_by_mod.items():
        for p in plist:
            wmin, wmax = _world_aabb(p["part_name"], p["pos3d"], p["rot3d_deg"], idx, mesh_cache)
            part_aabbs.append((prefix, p["id"], p["part_name"], wmin, wmax, p))
            for i in range(3):
                gmin[i] = min(gmin[i], wmin[i])
                gmax[i] = max(gmax[i], wmax[i])

    # Check inter-module overlaps via fast AABB broad-phase + exact 3D SAT/OBB narrow-phase
    adjacent_pairs = {(e["parent"], e["prefix"]) for e in ASSEMBLY_PLAN if e["parent"]}
    adjacent_pairs |= {(b, a) for a, b in adjacent_pairs}
    overlaps = []
    for i in range(len(part_aabbs)):
        m1, id1, pn1, a1, b1, p1 = part_aabbs[i]
        for j in range(i + 1, len(part_aabbs)):
            m2, id2, pn2, a2, b2, p2 = part_aabbs[j]
            if m1 == m2:
                continue
            # Fast AABB broad-phase rejection
            if (
                min(b1[0], b2[0]) <= max(a1[0], a2[0])
                or min(b1[1], b2[1]) <= max(a1[1], a2[1])
                or min(b1[2], b2[2]) <= max(a1[2], a2[2])
            ):
                continue
            # Narrow-phase exact 3D SAT/OBB penetration depth
            pen = _obb_overlap_depth(p1, p2, idx, mesh_cache)
            # Adjacent docking port skirts overlap visually by up to ~0.12m across the flush collar face
            is_adj = (m1, m2) in adjacent_pairs
            is_dock_pair = ("dock" in pn1.lower() or "attach" in pn1.lower()) and ("dock" in pn2.lower() or "attach" in pn2.lower())
            tol = 0.14 if (is_adj and is_dock_pair) else 0.05
            if pen > tol:
                overlaps.append(f"OVERLAP ({m1}:{id1} [{pn1}] vs {m2}:{id2} [{pn2}]): sat_pen={pen:.3f}m")

    # Verify Helios 2 parked envelope (nose at Helios berth Z_berth extending -Z to Z_berth - 33.5m, span +-19m in X, +-5m in Y)
    helios_berth_z = min(
        p["pos3d"][2] - 0.283
        for p in world_parts_by_mod.get("m2b", [])
        if p["part_name"] == "dockingPort2"
    ) if "m2b" in world_parts_by_mod else -35.0
    helios_intrusions = []
    for m, pid, pn, a, b, _ in part_aabbs:
        # Check entire forward half-space strictly ahead of Helios 2 docking plane (Z < helios_berth_z - 0.10)
        if a[2] < helios_berth_z - 0.10:
            helios_intrusions.append(f"{pid} ({pn}) Zmin={a[2]:.2f} < berth {helios_berth_z:.2f}")

    # Check Centrifuge-to-Truss and Depot-to-Truss axial clearances
    cent_zmax = max(b[2] for m, _, pn, a, b, _ in part_aabbs if pn == "sspx-expandable-centrifuge-375-1") if any(pn == "sspx-expandable-centrifuge-375-1" for _, _, pn, _, _, _ in part_aabbs) else -99.0
    cent_zmin = min(a[2] for m, _, pn, a, b, _ in part_aabbs if pn == "sspx-expandable-centrifuge-375-1") if any(pn == "sspx-expandable-centrifuge-375-1" for _, _, pn, _, _, _ in part_aabbs) else -99.0
    truss_zmin = min(a[2] for m, _, _, a, b, _ in part_aabbs if m in ("m4p1", "m4p2", "m4s1", "m4s2")) if "m4p1" in world_parts_by_mod else 0.0
    truss_zmax = max(b[2] for m, _, _, a, b, _ in part_aabbs if m in ("m4p1", "m4p2", "m4s1", "m4s2")) if "m4p1" in world_parts_by_mod else 0.0
    depot_arm_zmin = min(a[2] for m, _, _, a, b, _ in part_aabbs if m in ("m6a", "m6b", "m6c")) if "m6a" in world_parts_by_mod else 99.0

    print("\n=== GEOMETRIC & CLEARANCE AUDIT ===")
    print(f"  Global Span: X=[{gmin[0]:+.2f}, {gmax[0]:+.2f}] ({gmax[0]-gmin[0]:.2f}m) | Y=[{gmin[1]:+.2f}, {gmax[1]:+.2f}] ({gmax[1]-gmin[1]:.2f}m) | Z=[{gmin[2]:+.2f}, {gmax[2]:+.2f}] ({gmax[2]-gmin[2]:.2f}m)")
    print(f"  Helios 2 Nose Berth Z: {helios_berth_z:.3f}m (Fore half-space intrusions: {len(helios_intrusions)})")
    print(f"  Helios 2 Berth -> Centrifuge Ring standoff: {abs(helios_berth_z - cent_zmin):.2f}m (Wings at Z={helios_berth_z-26.0:.1f}m -> {abs((helios_berth_z-26.0)-cent_zmin):.2f}m clear of ring!)")
    print(f"  Centrifuge Zmax ({cent_zmax:+.2f}m) -> Solar Truss Zmin ({truss_zmin:+.2f}m): {truss_zmin - cent_zmax:.2f}m axial clearance")
    print(f"  Solar Truss Zmax ({truss_zmax:+.2f}m) -> 3-Way Depot Arms Zmin ({depot_arm_zmin:+.2f}m): {depot_arm_zmin - truss_zmax:.2f}m axial clearance")
    print(f"  Inter-module overlaps found: {len(overlaps)}")
    for ov in overlaps[:15]:
        print(f"    [WARN] {ov}")
    for hi in helios_intrusions[:10]:
        print(f"    [ERR] Helios intrusion: {hi}")

    if errors or overlaps or helios_intrusions:
        print(f"\n[FAIL] {len(errors)} errors, {len(overlaps)} overlaps, {len(helios_intrusions)} Helios intrusions")
        for e in errors:
            print(f"  [ERR] {e}")
        return 1

    # Assemble final bas_assembled.json
    assembled = {
        "schema_version": 1,
        "mode": "vab",
        "id": "bas_assembled",
        "name": "B.A.S. — 3.75 m Modular Orbital Station (Assembled)",
        "designation": "OOPS-BAS-01",
        "subtitle": (
            f"15-Launch Hybrid (7× 3.75m Hero Rockets + 8× Reusable Helios 2 Bay Flights) • {len(all_parts)} Parts • "
            f"{total_dry:.1f} t Dry / {total_dry + total_fuel:.1f} t Full Wet • "
            f"43 Seats (12-Crew Hab + 14-Crew Spin-G Centrifuge + 66k Snacks = 21.5 yr @ 80% ECLSS) • "
            f"Unobstructed Helios 2 Nose Terminal • Science Lab + Cupola + RA-100 Comms • "
            f"1,000 EC/s Solar + 3,000 kW Radiators • Big 3-Way 90° LFO/LH2/CH4+MP Depot"
        ),
        "program": "B.A.S.",
        "facility": "VAB",
        "gravity_ms2": 9.80665,
        "dimensions": {
            "length_m": round(gmax[2] - gmin[2], 2),
            "wingspan_x_m": round(gmax[0] - gmin[0], 2),
            "height_y_m": round(gmax[1] - gmin[1], 2),
            "standing_height_m": round(gmax[1] - gmin[1], 2),
            "core_diameter_m": 3.75,
            "centrifuge_diameter_m": 24.28,
            "helios2_berth_z_m": round(helios_berth_z, 3),
            "helios2_boom_standoff_m": round(abs(helios_berth_z - cent_zmin), 2),
            "truss_to_centrifuge_clearance_m": round(truss_zmin - cent_zmax, 2),
            "truss_to_depot_arms_clearance_m": round(depot_arm_zmin - truss_zmax, 2),
            "total_launches": len(ASSEMBLY_PLAN),
            "crew_capacity_total": 43,
            "nominal_crew": 12,
            "solar_peak_ec_s": 1000.0,
            "radiator_rejection_kw": 3000.0,
            "cryo_zbo_load_ec_s": 8.33,
            "snacks_capacity_u": 66000,
            "snacks_endurance_years_12crew_80pct": 21.5,
            "soil_recycling_capacity_per_day": 87.0,
        },
        "staging": [
            {
                "stage": idx_s + 1,
                "name": f"Launch {idx_s + 1}: {ms['label']}",
                "engine": "Modular Orbital Assembly via Kronos 1 / Atlas 2 / Titan 2",
                "propellant": f"{ms['parts']} parts | {ms['dry_t']} t dry / {ms['wet_t']} t full wet | ${ms['cost']:,}",
                "wet_mass_t": ms["wet_t"],
                "dry_mass_t": ms["dry_t"],
                "vac_dv_ms": 0,
            }
            for idx_s, ms in enumerate(mod_summaries)
        ],
        "views": {
            "side": {
                "title": "B.A.S. — 3.75 m MODULAR ORBITAL STATION (ASSEMBLED FRONT/XY ELEVATION)",
                "subtitle": (
                    f"{len(all_parts)} Parts • {gmax[0]-gmin[0]:.1f}m Span × {gmax[1]-gmin[1]:.1f}m Tall × {gmax[2]-gmin[2]:.1f}m Long • "
                    f"{total_dry:.1f} t Dry / {total_dry+total_fuel:.1f} t Full Propellant Depot"
                ),
                "y_min": round(gmin[0] - 2.0, 1),
                "y_max": round(gmax[0] + 2.0, 1),
                "z_min": round(gmin[1] - 2.0, 1),
                "z_max": round(gmax[1] + 2.0, 1),
            }
        },
        "checklist": [
            "ASSEMBLY SEQUENCE (200 x 200 km 0.0 deg LKO): Launch 1 Core -> Launch 2 Hab/ECLSS (-Z) -> Launch 3 Centrifuge & Helios 2 Berth (-Z) -> Launches 4-5 Science (+Y) & Airlock/ERV (-Y) -> Launches 6-7 Port & Stbd ISS Solar/Thermal Trusses (±X) -> Launch 8 Depot Spine (+Z) -> Launches 9-11 3-Way 90° LFO / LH2 / CH4+MP Depot Arms.",
            "CROSSFEED SAFETY: Disable Fuel Crossfeed on ALL visiting-ship docking ports (Helios 2 Berth, Athena 3 ERV, and the 3 Depot Arm tip berths) until propellant transfer is intentionally commanded.",
            "CRYO ZBO & THERMAL ACTIVATION: Extend all 8x OKEB-45 'Nautilus' solar wings (1,000 EC/s) and all 4x TCS-Large + 4x XR-500 active radiators (3,000 kW) BEFORE docking Mod 6B (LH2) and Mod 6C (LqdMethane) so ZBO cooling (8.33 EC/s) stays 100% locked through Kerbin eclipses.",
            "HABITATION & ECLSS: Deploy PXL-E 'Mercury' centrifuge after docking Mod 2B (22+ m clear of Solar Truss, 11.8 m clear behind Helios 2 nose berth); enable SoilRecycler on PXL-1 'Hostel' + PXL-R4NCH-3R Hydroponics for 80%+ closed-loop Snacks recycling (>830 days autonomy for 12 crew).",
            "VISITING SHIP OPS: Helios 2 docks nose-first (mk4nose-docking, size1) on Mod 2B fore -Z port (Z=-35.5m) with 360-deg roll freedom; Athena 3 ERV parks at Mod 3B Nadir -Y port for instant Kerbin escape; Odysseus 1 docks at Mod 6B LH2 arm Clamp-O-Tron Sr. tip (120 deg arm, 29 m clear of neighboring arms).",
            "AUTOSTRUT HYGIENE: Set all 3.75m inter-module Grande ports and Depot Arms to Autostrut: Grandparent (never Heaviest Part across docked visiting tankers!) and enable Rigid Attachment on the 3-way Depot Manifold.",
        ],
        "parts": all_parts,
    }

    out_path = BLUEPRINTS_DIR / "bas_assembled.json"
    out_path.write_text(json.dumps(assembled, indent=2), encoding="utf-8")
    print(f"\n[SUCCESS] Wrote {out_path} ({len(all_parts)} parts, {total_dry:.2f} t dry / {total_dry+total_fuel:.2f} t wet, ${total_cost:,})")
    print("  Resources:", {k: round(v, 1) for k, v in sorted(total_res.items())})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
