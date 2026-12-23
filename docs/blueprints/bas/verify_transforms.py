#!/usr/bin/env python3
"""Verify exact Three.js RH basis vectors for unity_euler_to_three_quat + key part geometry."""
from __future__ import annotations

import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from tools.mu_parser import PartConfigIndex, build_part_mesh, quat_rotate_vec, unity_euler_to_three_quat

def show_rot(label: str, rx: float, ry: float, rz: float) -> None:
    q = tuple(unity_euler_to_three_quat(rx, ry, rz))
    ex = quat_rotate_vec(q, (1.0, 0.0, 0.0))
    ey = quat_rotate_vec(q, (0.0, 1.0, 0.0))
    ez = quat_rotate_vec(q, (0.0, 0.0, 1.0))
    print(f"{label:28s} rot3d=[{rx:6.1f},{ry:6.1f},{rz:6.1f}] -> +X=({ex[0]:+.3f},{ex[1]:+.3f},{ex[2]:+.3f})  +Y=({ey[0]:+.3f},{ey[1]:+.3f},{ey[2]:+.3f})  +Z=({ez[0]:+.3f},{ez[1]:+.3f},{ez[2]:+.3f})")

print("=== CANONICAL ROT3D_DEG -> THREE.JS RH BASIS ===")
show_rot("+Y (Zenith / Up)", 0, 0, 0)
show_rot("-Y (Nadir / Down)", 0, 0, 180)
show_rot("-Y via X180", 180, 0, 0)
show_rot("+X (Starboard)", 0, 0, -90)
show_rot("-X (Port)", 0, 0, 90)
show_rot("+Z (Aft / Depot)", -90, 0, 0)
show_rot("-Z (Fore / Hab)", 90, 0, 0)
show_rot("Arm A (+Y, 0 deg)", 0, 0, 0)
show_rot("Arm B (+X/-Y, 120 deg)", 0, 0, -120)
show_rot("Arm C (-X/-Y, 240 deg)", 0, 0, 120)
print("--- Solar OKEB-45 (local -X extends out, +X is attach face) ---")
show_rot("OKEB extend +Y", 0, 0, -90)
show_rot("OKEB extend -Y", 0, 0, 90)
show_rot("OKEB extend +Z", 0, -90, 0)
show_rot("OKEB extend -Z", 0, 90, 0)
print("--- foldingRadLarge (attach=[0,0,+0.1] dir=[0,0,-1], long along Y) ---")
show_rot("RadLarge face +Z, span X", 0, 0, 90)
show_rot("RadLarge face -Z, span X", 0, 180, 90)
show_rot("RadLarge face +Y, span X", 90, 0, 90)
show_rot("RadLarge face -Y, span X", -90, 0, 90)
print("--- XR-500 (attach=[0,0,0] dir=[-1,0,0], panel +X) ---")
show_rot("XR500 extend +Z", 0, 90, 0)
show_rot("XR500 extend -Z", 0, -90, 0)
show_rot("XR500 extend +Y", 0, 0, 90)
show_rot("XR500 extend -Y", 0, 0, -90)

# Check PXL-F 'Pilgrim' ring Y location and PXL-AR / PPD-AR / PAS-AR saddle geometry
idx = PartConfigIndex.load()
for pn in ["sspx-expandable-centrifuge-375-2", "sspx-attach-375-1", "sspx-attach-25-1", "sspx-attach-125-1"]:
    m = build_part_mesh(pn, idx)
    print(f"\n=== {pn} SUBMESH Y BANDS (outer radius > 2m or key collars) ===")
    for sm in m["submeshes"]:
        pts = sm.get("positions") or []
        bt = sm.get("base_transform")
        if not pts:
            continue
        from tools.mu_parser import mat4_from_trs
        mat = mat4_from_trs((bt[0],bt[1],bt[2]),(bt[3],bt[4],bt[5],bt[6]),(bt[7],bt[8],bt[9])) if bt else None
        mn = [1e9,1e9,1e9]; mx = [-1e9,-1e9,-1e9]
        for k in range(0, len(pts), 3):
            vx,vy,vz = pts[k],pts[k+1],pts[k+2]
            if mat:
                x = mat[0][0]*vx+mat[0][1]*vy+mat[0][2]*vz+mat[0][3]
                y = mat[1][0]*vx+mat[1][1]*vy+mat[1][2]*vz+mat[1][3]
                z = mat[2][0]*vx+mat[2][1]*vy+mat[2][2]*vz+mat[2][3]
            else:
                x,y,z = vx,vy,vz
            mn[0]=min(mn[0],x); mn[1]=min(mn[1],y); mn[2]=min(mn[2],z)
            mx[0]=max(mx[0],x); mx[1]=max(mx[1],y); mx[2]=max(mx[2],z)
        rmax = max(abs(mn[0]), abs(mx[0]), abs(mn[2]), abs(mx[2]))
        if pn != "sspx-expandable-centrifuge-375-2" or rmax > 2.5:
            print(f"  {sm['name']:28s} Y=[{mn[1]:+.2f}, {mx[1]:+.2f}] Rmax={rmax:.2f}")
