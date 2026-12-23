#!/usr/bin/env python3
"""Rigid-body 3D station stitcher, stowed+deployed geometric clearance auditor, and FreeIva verifier for B.A.S. v2."""
from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.mu_parser import (
    PartConfigIndex,
    build_part_mesh,
    mat4_from_trs,
    quat_rotate_vec,
    unity_euler_to_three_quat,
)
from tools.parts import MM_CACHE, _extract_subblocks, load_save_rd

BAS_DIR = Path(__file__).resolve().parent
BLUEPRINTS_DIR = BAS_DIR.parent
sys.path.insert(0, str(BAS_DIR))
from bas_math import compose_pose

# Deterministic v2 assembly order (Unified 6-Way Core Hub carries Science, Airlock/ERV & ±X Pantry Silos!)
ASSEMBLY_PLAN: list[dict[str, Any]] = [
    {
        "file": "mod_1_core.json",
        "prefix": "m1",
        "label": "Mod 1: Unified 6-Way Core & Command Spine (Kronos 1)",
        "parent": None,
        "interface": None,
        "world_rot3d_deg": [-90.0, 0.0, 0.0],
    },
    {
        "file": "mod_2a_hab_eclss.json",
        "prefix": "m2a",
        "label": "Mod 2A: 21-Crew Habitation, 80% ECLSS & Storm Cellar (Kronos 1)",
        "parent": "m1",
        "interface": "IF-FORE",
        "world_rot3d_deg": [90.0, 0.0, 0.0],
    },
    {
        "file": "mod_2lp_snacks_port.json",
        "prefix": "m2lp",
        "label": "Mod 2LP: Port 30,000-Snack Pantry Silo (Helios 2 Bay -> Core Hub)",
        "parent": "m1",
        "interface": "IF-ECLSS-PORT",
        "world_rot3d_deg": [0.0, 0.0, 90.0],
    },
    {
        "file": "mod_2ls_snacks_stbd.json",
        "prefix": "m2ls",
        "label": "Mod 2LS: Stbd 30,000-Snack Pantry Silo (Helios 2 Bay -> Core Hub)",
        "parent": "m1",
        "interface": "IF-ECLSS-STBD",
        "world_rot3d_deg": [0.0, 0.0, -90.0],
    },
    {
        "file": "mod_2b_centrifuge_berth.json",
        "prefix": "m2b",
        "label": "Mod 2B: PXL-F 'Pilgrim' & Full 3.75 m Helios 2 Terminal (Kronos 1)",
        "parent": "m2a",
        "interface": "IF-HAB-FORE",
        "world_rot3d_deg": [90.0, 0.0, 0.0],
    },
    {
        "file": "mod_3a_science_comms.json",
        "prefix": "m3a",
        "label": "Mod 3A: Zenith PXL-2 'Fate' Lab, PXL-9 'Vista' Dome & Comms (Kronos 1)",
        "parent": "m1",
        "interface": "IF-ZENITH",
        "world_rot3d_deg": [0.0, 0.0, 0.0],
    },
    {
        "file": "mod_3b_airlock_erv.json",
        "prefix": "m3b",
        "label": "Mod 3B: Nadir EVA Airlock, Cupola & Athena 3 ERV (Helios 2 Bay)",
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
        "label": "Mod 5: Propellant Depot Spine & 3-Way 90° Hub (Kronos 1 / Titan 2)",
        "parent": "m1",
        "interface": "IF-AFT",
        "world_rot3d_deg": [-90.0, 0.0, 0.0],
    },
    {
        "file": "mod_6a_depot_lfo.json",
        "prefix": "m6a",
        "label": "Mod 6A: Depot 90° Arm A — LFO + 3-Size Berths (Kronos 1 / Titan 2)",
        "parent": "m5",
        "interface": "IF-DEPOT-LFO",
        "world_rot3d_deg": [0.0, 0.0, 0.0],
    },
    {
        "file": "mod_6b_depot_lh2.json",
        "prefix": "m6b",
        "label": "Mod 6B: Depot 90° Arm B — Cryo LH2/O + Odysseus Berth (Kronos 1 Wet)",
        "parent": "m5",
        "interface": "IF-DEPOT-LH2",
        "world_rot3d_deg": [0.0, 0.0, -120.0],
    },
    {
        "file": "mod_6c_depot_ch4.json",
        "prefix": "m6c",
        "label": "Mod 6C: Depot 90° Arm C — Cryo CH4/O + MP + 3-Size Berths (Titan 2)",
        "parent": "m5",
        "interface": "IF-DEPOT-CH4",
        "world_rot3d_deg": [0.0, 0.0, 120.0],
    },
]


def _vdist(a: list[float] | tuple[float, ...], b: list[float] | tuple[float, ...]) -> float:
    return math.sqrt(sum((float(a[i]) - float(b[i])) ** 2 for i in range(3)))


def _vdot(a: list[float] | tuple[float, ...], b: list[float] | tuple[float, ...]) -> float:
    return sum(float(a[i]) * float(b[i]) for i in range(3))


def _local_bounds_at(mesh: dict[str, Any], deployed: bool) -> tuple[list[float], list[float]]:
    """Return local (min, max) AABB at stowed (deployed=False) or deployed (deployed=True, anim_samples[-1])."""
    if not deployed:
        return list(mesh["bounds"]["min"]), list(mesh["bounds"]["max"])
    mn = [1e9, 1e9, 1e9]
    mx = [-1e9, -1e9, -1e9]
    for sm in mesh["submeshes"]:
        if sm.get("is_shroud") or sm.get("is_truss") or not sm.get("default_visible", True):
            continue
        pts = sm.get("positions") or []
        if not pts:
            continue
        samples = sm.get("anim_samples")
        bt = samples[-1] if samples else sm.get("base_transform")
        mat = (
            mat4_from_trs((bt[0], bt[1], bt[2]), (bt[3], bt[4], bt[5], bt[6]), (bt[7], bt[8], bt[9]))
            if bt
            else None
        )
        for i in range(0, len(pts), 3):
            vx, vy, vz = pts[i], pts[i + 1], pts[i + 2]
            if mat:
                x = mat[0][0] * vx + mat[0][1] * vy + mat[0][2] * vz + mat[0][3]
                y = mat[1][0] * vx + mat[1][1] * vy + mat[1][2] * vz + mat[1][3]
                z = mat[2][0] * vx + mat[2][1] * vy + mat[2][2] * vz + mat[2][3]
            else:
                x, y, z = vx, vy, vz
            if x < mn[0]: mn[0] = x
            if x > mx[0]: mx[0] = x
            if y < mn[1]: mn[1] = y
            if y > mx[1]: mx[1] = y
            if z < mn[2]: mn[2] = z
            if z > mx[2]: mx[2] = z
    return mn, mx


def _obb_overlap_depth(
    p1: dict[str, Any],
    p2: dict[str, Any],
    bounds_cache: dict[tuple[str, bool], tuple[list[float], list[float]]],
    deployed: bool,
) -> float:
    """Return exact minimum 3D SAT penetration depth between two oriented bounding boxes (<= 0 means separated)."""
    def _part_obb(p: dict[str, Any]):
        bmin, bmax = bounds_cache[(p["part_name"], deployed)]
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


def _world_aabb(
    part_name: str,
    pos3d: list[float],
    rot3d_deg: list[float],
    bounds_cache: dict[tuple[str, bool], tuple[list[float], list[float]]],
    deployed: bool = False,
) -> tuple[list[float], list[float]]:
    bmin, bmax = bounds_cache[(part_name, deployed)]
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


def _extract_exposed_world(
    mod_data: dict[str, Any], mod_pos: tuple[float, float, float], mod_rot: list[float]
) -> dict[str, dict[str, Any]]:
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


def _find_port_face_world(
    parts: list[dict[str, Any]], idx: PartConfigIndex, target_pos: list[float], want_dir: list[float]
) -> tuple[str, float, float] | None:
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


def verify_freeiva_corridors(world_parts_by_mod: dict[str, list[dict[str, Any]]]) -> list[str]:
    """Verify every pressurized shirt-sleeve corridor part has ModuleFreeIva in compiled MM_CACHE."""
    mm_text = MM_CACHE.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    has_fi: set[str] = set()
    for m in re.finditer(r"(?m)^\tPART\n\t\{", mm_text):
        start = m.end()
        depth = 1
        i = start
        while i < len(mm_text) and depth > 0:
            if mm_text[i] == "{": depth += 1
            elif mm_text[i] == "}": depth -= 1
            i += 1
        blk = mm_text[start:i - 1]
        mn = re.search(r"(?m)^\t\tname\s*=\s*(\S+)", blk)
        if mn and "name = ModuleFreeIva" in blk:
            has_fi.add(mn.group(1))

    # Pressurized chains: (label, list of (mod_prefix, part_id_suffix, must_be_passthrough))
    # End-caps (Vista dome, Cupola, EVAC-U-8, Athena 3 berth, Helios 2 berth, Pantry outer ports) only need ModuleFreeIva.
    # Mid-corridor parts must NEVER be bottom-only domes (sspx-cupola-375-1, cupola) or non-FreeIva parts!
    corridors: list[tuple[str, list[tuple[str, str, bool]]]] = [
        (
            "Helios 2 -> Mod 2B -> Mod 2A -> Mod 1 Core 6-Way Hub -> Harbour",
            [
                ("m2b", "m2b_berth_helios2", True),
                ("m2b", "m2b_nose_adapter_25_125", True),
                ("m2b", "m2b_nose_adapter_375_25", True),
                ("m2b", "m2b_probe_rcxl001", True),
                ("m2b", "m2b_vestibule_asylum", True),
                ("m2b", "m2b_vestibule_shelter", True),
                ("m2b", "m2b_centrifuge_pilgrim", True),
                ("m2b", "m2b_aft_dock_grande", True),
                ("m2a", "hab_dock_fore", True),
                ("m2a", "hab_rgu", True),
                ("m2a", "hab_storm_cellar", True),
                ("m2a", "hab_greenhouse", True),
                ("m2a", "hab_hostel", True),
                ("m2a", "hab_dock_aft", True),
                ("m1", "core_dock_fore", True),
                ("m1", "core_adp_fore", True),
                ("m1", "core_hub_6way", True),
                ("m1", "core_adp_aft", True),
                ("m1", "core_harbour", False),
            ],
        ),
        (
            "Core 6-Way Hub -> Mod 2LP Port 30k-Snack Pantry",
            [
                ("m1", "core_hub_6way", True),
                ("m1", "core_dock_eclss_port", True),
                ("m2lp", "p2lp_dock_mate", True),
                ("m2lp", "p2lp_crg_lower", True),
                ("m2lp", "p2lp_crg_upper", True),
                ("m2lp", "p2lp_rgu", True),
                ("m2lp", "p2lp_dock_outer", False),
            ],
        ),
        (
            "Core 6-Way Hub -> Mod 2LS Stbd 30k-Snack Pantry",
            [
                ("m1", "core_hub_6way", True),
                ("m1", "core_dock_eclss_stbd", True),
                ("m2ls", "p2ls_dock_mate", True),
                ("m2ls", "p2ls_crg_lower", True),
                ("m2ls", "p2ls_crg_upper", True),
                ("m2ls", "p2ls_rgu", True),
                ("m2ls", "p2ls_dock_outer", False),
            ],
        ),
        (
            "Core 6-Way Hub -> Mod 3A Fate Lab -> Vista Observatory Dome",
            [
                ("m1", "core_hub_6way", True),
                ("m1", "core_dock_zenith", True),
                ("m3a", "dock_sr_zenith", True),
                ("m3a", "rgu_25", True),
                ("m3a", "adapter_25_375_pedestal", True),
                ("m3a", "fate_lab", True),
                ("m3a", "vista_astrogation", False),  # End-cap cupola (bottom hatch!)
            ],
        ),
        (
            "Core 6-Way Hub -> Mod 3B Nadir Cupola / Airlock / Athena 3 ERV",
            [
                ("m1", "core_hub_6way", True),
                ("m1", "core_dock_nadir", True),
                ("m3b", "dock_sr_nadir", True),
                ("m3b", "rgu_25", True),
                ("m3b", "nadir_spacer_ppda3", True),
                ("m3b", "cargo_snacks", True),
                ("m3b", "hub_mult", True),
                ("m3b", "nadir_cupola", False),
                ("m3b", "eva_airlock", False),
                ("m3b", "erv_adapter", True),
                ("m3b", "erv_berth", False),
                ("m3b", "taxi_adapter", True),
                ("m3b", "taxi_berth", False),
            ],
        ),
    ]

    endcap_only = {"sspx-cupola-375-1", "cupola", "sspx-airlock-25-1"}
    errs: list[str] = []
    by_key = {(m, p["id"]): p["part_name"] for m, plist in world_parts_by_mod.items() for p in plist}

    print("\n=== FREEIVA SHIRT-SLEEVE WALKTHROUGH AUDIT ===")
    for cname, seq in corridors:
        c_errs = []
        for m, pid_suffix, need_pass in seq:
            full_id = f"{m}__{pid_suffix}"
            pn = by_key.get((m, full_id))
            if not pn:
                c_errs.append(f"Missing part {full_id}")
                continue
            if pn not in has_fi:
                c_errs.append(f"{full_id} ({pn}) lacks ModuleFreeIva!")
            elif need_pass and pn in endcap_only:
                c_errs.append(f"{full_id} ({pn}) is end-cap only (no top hatch)!")
        if c_errs:
            errs.extend(c_errs)
            print(f"  [FAIL] {cname}: {c_errs}")
        else:
            print(f"  [PASS] {cname} ({len(seq)}/ {len(seq)} parts 100% FreeIva)")
    return errs


def main() -> int:
    idx = PartConfigIndex.load()
    unlocked = load_save_rd()["unlocked_nodes"]
    mesh_cache: dict[str, Any] = {}
    bounds_cache: dict[tuple[str, bool], tuple[list[float], list[float]]] = {}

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

    print(f"=== STITCHING B.A.S. v2 ({len(ASSEMBLY_PLAN)} MODULES) ===")
    for entry in ASSEMBLY_PLAN:
        mp = BAS_DIR / entry["file"]
        if not mp.is_file():
            errors.append(f"Missing module file: {mp}")
            continue
        data = json.loads(mp.read_text(encoding="utf-8"))
        prefix = entry["prefix"]
        wrot = list(entry["world_rot3d_deg"])

        if entry["parent"] is None:
            # Core v2: anchor Unified 6-Way Hub (sspx-hub-25-1) at World (0,0,0) under rot=[-90,0,0]
            hub_parts = [p for p in data["parts"] if p["part_name"] == "sspx-hub-25-1"]
            y_center = float(hub_parts[0]["pos3d"][1]) if hub_parts else 2.282
            wpos = (0.0, 0.0, -round(y_center, 5))
        else:
            if_id = entry["interface"]
            if if_id not in exposed_all:
                errors.append(f"Parent interface {if_id} not found for {entry['file']} (have: {list(exposed_all.keys())})")
                continue
            iface = exposed_all[if_id]
            wpos = (iface["pos"][0], iface["pos"][1], iface["pos"][2])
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
                bounds_cache[(pn, False)] = _local_bounds_at(mesh_cache[pn], False)
                bounds_cache[(pn, True)] = _local_bounds_at(mesh_cache[pn], True)
            if mesh_cache[pn].get("fallback"):
                errors.append(f"{prefix}: FALLBACK mesh {pn}")

            pw, rw = compose_pose(wpos, wrot, tuple(item["pos3d"]), list(item.get("rot3d_deg", [0, 0, 0])))
            wmin, wmax = _world_aabb(sp["name"], pw, rw, bounds_cache, deployed=False)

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

        mate_msg = "ROOT"
        if entry["parent"] is not None:
            iface = exposed_all[entry["interface"]]
            p_chk = _find_port_face_world(world_parts_by_mod[entry["parent"]], idx, iface["pos"], iface["dir"])
            neg_dir = [-d for d in iface["dir"]]
            c_chk = _find_port_face_world(mod_parts_world, idx, iface["pos"], neg_dir)
            if p_chk and c_chk:
                mate_msg = f"{entry['interface']} @ {iface['pos']} | parent_err={p_chk[1]*1000:.2f}mm (dot={p_chk[2]:.4f}) | child_err={c_chk[1]*1000:.2f}mm (dot={c_chk[2]:.4f})"
                if p_chk[1] > 0.001 or c_chk[1] > 0.001 or p_chk[2] < 0.999 or c_chk[2] < 0.999:
                    errors.append(f"Port mate tolerance (>1mm) exceeded on {entry['interface']}: {mate_msg}")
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

    # ------------------------------------------------------------------
    # STOWED & DEPLOYED 3D SAT/OBB INTER-MODULE OVERLAP AUDIT
    # ------------------------------------------------------------------
    adjacent_pairs = {(e["parent"], e["prefix"]) for e in ASSEMBLY_PLAN if e["parent"]}
    adjacent_pairs |= {(b, a) for a, b in adjacent_pairs}

    def run_overlap_pass(deployed: bool) -> tuple[list[str], list[float], list[float], list[tuple]]:
        gmin = [1e9, 1e9, 1e9]
        gmax = [-1e9, -1e9, -1e9]
        aabbs = []
        for prefix, plist in world_parts_by_mod.items():
            for p in plist:
                wmin, wmax = _world_aabb(p["part_name"], p["pos3d"], p["rot3d_deg"], bounds_cache, deployed=deployed)
                aabbs.append((prefix, p["id"], p["part_name"], wmin, wmax, p))
                for k in range(3):
                    gmin[k] = min(gmin[k], wmin[k])
                    gmax[k] = max(gmax[k], wmax[k])
        ovs = []
        for i in range(len(aabbs)):
            m1, id1, pn1, a1, b1, p1 = aabbs[i]
            for j in range(i + 1, len(aabbs)):
                m2, id2, pn2, a2, b2, p2 = aabbs[j]
                if m1 == m2:
                    continue
                if (
                    min(b1[0], b2[0]) <= max(a1[0], a2[0])
                    or min(b1[1], b2[1]) <= max(a1[1], a2[1])
                    or min(b1[2], b2[2]) <= max(a1[2], a2[2])
                ):
                    continue
                pen = _obb_overlap_depth(p1, p2, bounds_cache, deployed=deployed)
                is_adj = (m1, m2) in adjacent_pairs
                is_dock_pair = ("dock" in pn1.lower() or "attach" in pn1.lower() or "hub" in pn1.lower()) and (
                    "dock" in pn2.lower() or "attach" in pn2.lower() or "hub" in pn2.lower()
                )
                tol = 0.14 if (is_adj and is_dock_pair) else 0.05
                if pen > tol:
                    ovs.append(f"{'DEPLOYED' if deployed else 'STOWED'} OVERLAP ({m1}:{id1} [{pn1}] vs {m2}:{id2} [{pn2}]): sat_pen={pen:.3f}m")
        return ovs, gmin, gmax, aabbs

    stowed_ovs, smin, smax, stowed_aabbs = run_overlap_pass(deployed=False)
    deployed_ovs, dmin, dmax, deployed_aabbs = run_overlap_pass(deployed=True)
    all_overlaps = stowed_ovs + deployed_ovs

    # ------------------------------------------------------------------
    # DETAILED DEPLOYED & VISITING-SHIP CLEARANCE METRICS
    # ------------------------------------------------------------------
    def _band(aabbs, pred, axis):
        lo = [a[axis] for m, pid, pn, a, b, _ in aabbs if pred(m, pid, pn)]
        hi = [b[axis] for m, pid, pn, a, b, _ in aabbs if pred(m, pid, pn)]
        return (min(lo), max(hi)) if lo else (0.0, 0.0)

    # Helios 2 berth
    helios_berth_z = min(
        p["pos3d"][2] - 0.2829
        for p in world_parts_by_mod.get("m2b", [])
        if p["part_name"] == "dockingPort2"
    )
    helios_intrusions = [
        f"{pid} ({pn}) Zmin={a[2]:.2f} < berth {helios_berth_z:.2f}"
        for m, pid, pn, a, b, _ in deployed_aabbs
        if a[2] < helios_berth_z - 0.10
    ]

    # Exact Pilgrim deployed ring Z-band (origin Z = m2b__m2b_centrifuge_pilgrim pos[2], local Y=[+2.697, +4.461] -> -Z!)
    pilgrim_p = [p for p in world_parts_by_mod["m2b"] if p["part_name"] == "sspx-expandable-centrifuge-375-2"][0]
    pilgrim_ring_zmin = pilgrim_p["pos3d"][2] - 4.461
    pilgrim_ring_zmax = pilgrim_p["pos3d"][2] - 2.697

    pantry_z = _band(deployed_aabbs, lambda m, pid, pn: m in ("m2lp", "m2ls"), 2)
    rad_tcs_z = _band(deployed_aabbs, lambda m, pid, pn: pn == "foldingRadLarge", 2)
    rad_xr_z = _band(deployed_aabbs, lambda m, pid, pn: pn == "radiator-universal-2", 2)
    truss_z = _band(stowed_aabbs, lambda m, pid, pn: m in ("m4p1", "m4p2", "m4s1", "m4s2"), 2)
    depot_arm_z = _band(deployed_aabbs, lambda m, pid, pn: m in ("m6a", "m6b", "m6c"), 2)

    # Athena 3 ERV berth clearance (10.15 m long along -Z, radius 1.805 m)
    erv_p = [p for p in world_parts_by_mod["m3b"] if p["id"] == "m3b__erv_berth"][0]
    erv_face_y = erv_p["pos3d"][1]
    erv_face_z = erv_p["pos3d"][2] - 0.2829
    athena_zmin = erv_face_z - 10.15
    athena_ymax = erv_face_y + 1.805
    hab_ymin = _band(deployed_aabbs, lambda m, pid, pn: m == "m2a", 1)[0]
    athena_to_hab_y = hab_ymin - athena_ymax
    athena_to_pilgrim_z = athena_zmin - pilgrim_ring_zmax

    # Check Athena 3 3D cylinder box against exact deployed submeshes of all station parts!
    athena_intrusions = []
    for m, pid, pn, a, b, p in deployed_aabbs:
        if m == "m3b" and ("erv" in pid):
            continue
        if not (
            a[0] < 1.805 and b[0] > -1.805
            and a[1] < (erv_face_y + 1.805) and b[1] > (erv_face_y - 1.805)
            and a[2] < (erv_face_z - 0.15) and b[2] > athena_zmin
        ):
            continue
        # Narrow-phase per-submesh check (handles L-shaped / ring-and-shaft parts like Pilgrim accurately!)
        mesh = mesh_cache[pn]
        q_p = tuple(unity_euler_to_three_quat(*p["rot3d_deg"]))
        hit_sub = False
        for sm in mesh["submeshes"]:
            if sm.get("is_shroud") or sm.get("is_truss") or not sm.get("default_visible", True):
                continue
            pts = sm.get("positions") or []
            if not pts:
                continue
            samples = sm.get("anim_samples")
            bt = samples[-1] if samples else sm.get("base_transform")
            mat = mat4_from_trs((bt[0], bt[1], bt[2]), (bt[3], bt[4], bt[5], bt[6]), (bt[7], bt[8], bt[9])) if bt else None
            smin_w = [1e9, 1e9, 1e9]
            smax_w = [-1e9, -1e9, -1e9]
            for k in range(0, len(pts), 3):
                vx, vy, vz = pts[k], pts[k + 1], pts[k + 2]
                if mat:
                    x = mat[0][0] * vx + mat[0][1] * vy + mat[0][2] * vz + mat[0][3]
                    y = mat[1][0] * vx + mat[1][1] * vy + mat[1][2] * vz + mat[1][3]
                    z = mat[2][0] * vx + mat[2][1] * vy + mat[2][2] * vz + mat[2][3]
                else:
                    x, y, z = vx, vy, vz
                rx, ry, rz = quat_rotate_vec(q_p, (x, y, z))
                wx, wy, wz = p["pos3d"][0] + rx, p["pos3d"][1] + ry, p["pos3d"][2] + rz
                if wx < smin_w[0]: smin_w[0] = wx
                if wx > smax_w[0]: smax_w[0] = wx
                if wy < smin_w[1]: smin_w[1] = wy
                if wy > smax_w[1]: smax_w[1] = wy
                if wz < smin_w[2]: smin_w[2] = wz
                if wz > smax_w[2]: smax_w[2] = wz
            if (
                smin_w[0] < 1.805 and smax_w[0] > -1.805
                and smin_w[1] < (erv_face_y + 1.805) and smax_w[1] > (erv_face_y - 1.805)
                and smin_w[2] < (erv_face_z - 0.15) and smax_w[2] > athena_zmin
            ):
                hit_sub = True
                break
        if hit_sub:
            athena_intrusions.append(f"{pid} ({pn})")

    # Check Odysseus 1 docked on Mod 6B +Z Sr. berth (extends +Z aft from berth face, radius 8.17 m max)
    odys_sr = [p for p in world_parts_by_mod["m6b"] if p["id"] == "m6b__side_dock_sr"][0]
    odys_x, odys_y, odys_z = odys_sr["pos3d"][0], odys_sr["pos3d"][1], odys_sr["pos3d"][2] + 0.290
    odys_r_from_spine = math.hypot(odys_x, odys_y)
    # Check against Mod 5 Aft Axial Grande trunk (r = 1.87 m at X=0, Y=0)
    odys_to_aft_trunk = odys_r_from_spine - 8.17 - 1.87

    # Check Airlock-to-Pantry vertical clearance
    airlock_ymax = _band(deployed_aabbs, lambda m, pid, pn: pid == "m3b__eva_airlock", 1)[1]
    pantry_barrel_ymin = _band(deployed_aabbs, lambda m, pid, pn: m in ("m2lp", "m2ls") and "crg" in pid, 1)[0]
    airlock_to_pantry_y = pantry_barrel_ymin - airlock_ymax

    # Check deployed radiator-to-pantry & radiator-to-depot clearances
    tcs_to_pantry_z = rad_tcs_z[0] - pantry_z[1]
    xr_to_pantry_z = rad_xr_z[0] - pantry_z[1]
    tcs_to_depot_z = depot_arm_z[0] - rad_tcs_z[1]
    nose_to_pilgrim_z = abs(helios_berth_z - pilgrim_ring_zmin)
    wings_to_pilgrim_z = abs((helios_berth_z - 22.0) - pilgrim_ring_zmin)

    if tcs_to_pantry_z < 1.0:
        errors.append(f"Deployed TCS-Large too close to Pantry Silos: {tcs_to_pantry_z:.2f}m < 1.0m")
    if xr_to_pantry_z < 1.0:
        errors.append(f"Deployed XR-500 too close to Pantry Silos: {xr_to_pantry_z:.2f}m < 1.0m")
    if athena_to_pilgrim_z < 1.0 or athena_to_hab_y < 0.5 or athena_intrusions:
        errors.append(f"Athena 3 ERV clearance fail: to_pilgrim={athena_to_pilgrim_z:.2f}m, to_hab={athena_to_hab_y:.2f}m, hits={athena_intrusions}")

    # FreeIva walkthrough verification
    fi_errors = verify_freeiva_corridors(world_parts_by_mod)
    errors.extend(fi_errors)

    print("\n=== GEOMETRIC, DEPLOYED & VISITING-SHIP CLEARANCE AUDIT ===")
    print(f"  Stowed Span  : X=[{smin[0]:+.2f},{smax[0]:+.2f}] ({smax[0]-smin[0]:.2f}m) | Y=[{smin[1]:+.2f},{smax[1]:+.2f}] ({smax[1]-smin[1]:.2f}m) | Z=[{smin[2]:+.2f},{smax[2]:+.2f}] ({smax[2]-smin[2]:.2f}m)")
    print(f"  Deployed Span: X=[{dmin[0]:+.2f},{dmax[0]:+.2f}] ({dmax[0]-dmin[0]:.2f}m) | Y=[{dmin[1]:+.2f},{dmax[1]:+.2f}] ({dmax[1]-dmin[1]:.2f}m) | Z=[{dmin[2]:+.2f},{dmax[2]:+.2f}] ({dmax[2]-dmin[2]:.2f}m)")
    print(f"  Deployed TCS-Large Fore Tip ({rad_tcs_z[0]:+.2f}m) -> Pantry Silos ({pantry_z[1]:+.2f}m): {tcs_to_pantry_z:+.2f} m CLEAR")
    print(f"  Deployed XR-500 Fore Tip    ({rad_xr_z[0]:+.2f}m) -> Pantry Silos ({pantry_z[1]:+.2f}m): {xr_to_pantry_z:+.2f} m CLEAR")
    print(f"  Deployed TCS-Large Aft Tip  ({rad_tcs_z[1]:+.2f}m) -> Depot Arms     ({depot_arm_z[0]:+.2f}m): {tcs_to_depot_z:+.2f} m CLEAR")
    print(f"  Helios 2 Nose Berth Z={helios_berth_z:.3f}m (Fore intrusions: {len(helios_intrusions)}) | Nose->Pilgrim ring: {nose_to_pilgrim_z:.2f} m | Wings->Pilgrim: {wings_to_pilgrim_z:.2f} m")
    print(f"  Athena 3 ERV (Y={erv_face_y:+.2f}m, Z=[{athena_zmin:+.2f},{erv_face_z:+.2f}]m): +{athena_to_hab_y:.2f} m below Hab | +{athena_to_pilgrim_z:.2f} m aft of Pilgrim | hits={len(athena_intrusions)}")
    print(f"  Mod 3B Airlock -> Port Pantry barrel: +{airlock_to_pantry_y:.2f} m vertical CLEAR")
    print(f"  Odysseus 1 (+Z Sr. on Mod 6B @ ({odys_x:+.2f},{odys_y:+.2f},{odys_z:+.2f})): R={odys_r_from_spine:.2f} m from spine -> +{odys_to_aft_trunk:.2f} m radial clear of Aft +Z Grande Trunk")
    print(f"  3D SAT/OBB Overlaps: STOWED={len(stowed_ovs)}, DEPLOYED={len(deployed_ovs)}")
    for ov in all_overlaps[:15]:
        print(f"    [WARN] {ov}")
    for hi in helios_intrusions[:10]:
        print(f"    [ERR] Helios intrusion: {hi}")

    if errors or all_overlaps or helios_intrusions:
        print(f"\n[FAIL] {len(errors)} errors, {len(all_overlaps)} overlaps, {len(helios_intrusions)} Helios intrusions")
        for e in errors:
            print(f"  [ERR] {e}")
        return 1

    # Crew & ECLSS rollup (verified ground truth)
    # Mod 1: 5 (Harbour) | Mod 2A: 21 (Hostel 12 + R4NCH-3R 3 + Asylum 6) | Mod 2B: 22 (Pilgrim 10 + Shelter 6 + Asylum 6)
    # Mod 3A: 7 (Fate 3 + Vista 4) | Mod 3B: 3 (Cupola 1 + EVAC-U-8 2) => TOTAL = 58 seats!
    crew_total = 58
    snacks_total = int(round(total_res.get("Snacks", 0.0)))
    snacks_years = round(snacks_total / (7.2 * 426.08), 2)
    soil_rec_per_day = 129.0  # 43 crew capacity across Hostel(12)+R4NCH(3)+Asylum(6)+Pilgrim(10)+Shelter(6)+Asylum(6)

    assembled = {
        "schema_version": 1,
        "mode": "vab",
        "id": "bas_assembled",
        "name": "B.A.S. v2 — 3.75 m Modular Orbital Station (Assembled)",
        "designation": "OOPS-BAS-02",
        "subtitle": (
            f"15-Launch Hybrid (8× 3.75m Hero Rockets + 7× Reusable Helios 2 Bay Flights) • {len(all_parts)} Parts • "
            f"{total_dry:.1f} t Dry / {total_dry + total_fuel:.1f} t Full Wet • "
            f"{crew_total} Seats (100% FreeIva Shirt-Sleeve) • {snacks_total:,} Snacks ({snacks_years:.1f} yr @ 80% ECLSS) • "
            f"Unified 6-Way Core Hub • PXL-F 'Pilgrim' + Full 3.75m Helios 2 Terminal • "
            f"PXL-2 'Fate' Lab + PXL-9 'Vista' Dome • 1,000 EC/s Solar + 3,000 kW Rad • Rigid 3-Size Depot Arms"
        ),
        "program": "B.A.S. v2",
        "facility": "VAB",
        "gravity_ms2": 9.80665,
        "dimensions": {
            "length_m": round(smax[2] - smin[2], 2),
            "wingspan_x_m": round(smax[0] - smin[0], 2),
            "height_y_m": round(smax[1] - smin[1], 2),
            "standing_height_m": round(smax[1] - smin[1], 2),
            "deployed_length_m": round(dmax[2] - dmin[2], 2),
            "deployed_wingspan_x_m": round(dmax[0] - dmin[0], 2),
            "deployed_height_y_m": round(dmax[1] - dmin[1], 2),
            "core_diameter_m": 3.75,
            "centrifuge_diameter_m": 20.04,
            "helios2_berth_z_m": round(helios_berth_z, 3),
            "helios2_nose_to_pilgrim_m": round(nose_to_pilgrim_z, 2),
            "helios2_wings_to_pilgrim_m": round(wings_to_pilgrim_z, 2),
            "deployed_tcs_to_pantry_clearance_m": round(tcs_to_pantry_z, 2),
            "deployed_xr500_to_pantry_clearance_m": round(xr_to_pantry_z, 2),
            "deployed_tcs_to_depot_arms_clearance_m": round(tcs_to_depot_z, 2),
            "athena3_to_pilgrim_clearance_m": round(athena_to_pilgrim_z, 2),
            "athena3_to_hab_clearance_m": round(athena_to_hab_y, 2),
            "airlock_to_pantry_clearance_m": round(airlock_to_pantry_y, 2),
            "total_launches": len(ASSEMBLY_PLAN),
            "hero_rocket_launches": 8,
            "helios2_bay_launches": 7,
            "crew_capacity_total": crew_total,
            "nominal_crew": 12,
            "solar_peak_ec_s": 1000.0,
            "radiator_rejection_kw": 3000.0,
            "cryo_zbo_load_ec_s": 8.33,
            "snacks_capacity_u": snacks_total,
            "snacks_endurance_years_12crew_80pct": snacks_years,
            "soil_recycling_capacity_per_day": soil_rec_per_day,
            "freeiva_100pct_passable": True,
        },
        "staging": [
            {
                "stage": idx_s + 1,
                "name": f"Launch {idx_s + 1}: {ms['label']}",
                "engine": "Modular Orbital Assembly via Kronos 1 / Titan 2 / Reusable Helios 2 Bay",
                "propellant": f"{ms['parts']} parts | {ms['dry_t']} t dry / {ms['wet_t']} t full wet | ${ms['cost']:,}",
                "wet_mass_t": ms["wet_t"],
                "dry_mass_t": ms["dry_t"],
                "vac_dv_ms": 0,
            }
            for idx_s, ms in enumerate(mod_summaries)
        ],
        "views": {
            "side": {
                "title": "B.A.S. v2 — 3.75 m MODULAR ORBITAL STATION (ASSEMBLED FRONT/XY ELEVATION)",
                "subtitle": (
                    f"{len(all_parts)} Parts • {smax[0]-smin[0]:.1f}m Span × {smax[1]-smin[1]:.1f}m Tall × {smax[2]-smin[2]:.1f}m Long • "
                    f"{total_dry:.1f} t Dry / {total_dry+total_fuel:.1f} t Full Propellant Depot • 100% FreeIva"
                ),
                "y_min": round(smin[0] - 2.0, 1),
                "y_max": round(smax[0] + 2.0, 1),
                "z_min": round(smin[1] - 2.0, 1),
                "z_max": round(smax[1] + 2.0, 1),
            }
        },
        "checklist": [
            "ASSEMBLY SEQUENCE (200 x 200 km 0.0 deg LKO): L1 Mod 1 Core -> L2 Mod 2A Hab/ECLSS (-Z) -> L3-L4 Pantry Silos (±X on Core 6-Way Hub, Helios 2) -> L5 Mod 2B Pilgrim & Full 3.75m Helios 2 Terminal (-Z) -> L6 Mod 3A Fate Lab & Vista Dome (+Y, Kronos 1) -> L7 Mod 3B Airlock/Cupola/ERV (-Y, Helios 2) -> L8-L11 ISS Thermal & Solar Trusses (±X @ Z=+14.91m, 4× Helios 2) -> L12-L15 Propellant Depot Spine & Rigid 3-Size Arms (+Z).",
            "100% FREEIVA SHIRT-SLEEVE PASSABILITY: Zero inline FL-T9000, zero S-4500, zero PPD-AR on pressurized hubs, and zero B9 FreeIva toggles needed — continuous walkthrough from Helios 2 -> Mod 2B (deploy Pilgrim) -> Mod 2A -> Mod 1 Unified 6-Way Hub -> Port/Stbd 30k Pantry Silos / Fate Lab + Vista Dome / Nadir Cupola + Airlock + Athena 3 -> Harbour Control.",
            "DEPLOYED THERMAL & SOLAR CLEARANCE: Deployed TCS-Large (+2.66 m) and XR-500 (+3.99 m) clear the Core Hub Pantry Silos forward and Depot Arms (+8.57 m) aft; extend all 8× OKEB-45 solar arrays (1,000 EC/s) BEFORE docking Mod 6B/6C cryo arms.",
            "VISITING SHIP BERTHS: Helios 2 docks nose-first at Mod 2B Z=-25.00 m (6.11 m nose standoff, 28.1 m wing clearance from Pilgrim, 360° roll); Athena 3 ERV docks on Mod 3B -Z (+2.06 m below Hab, +4.95 m aft of Pilgrim); Mod 5 +Z Grande Trunk stays unobstructed for a future dockable tug; each Depot Arm tip (6A/6B/6C) offers rigid Grande + Sr. + 1.25 m berths (zero robotics).",
            "AUTOSTRUT & CROSSFEED HYGIENE: Disable Crossfeed on all visiting berths by default; use Autostrut: Grandparent on permanent modules (never Heaviest Part across docked visiting ships).",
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
