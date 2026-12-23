#!/usr/bin/env python3
"""Inspect submeshes and deployed animation extents for key B.A.S. parts."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from tools.mu_parser import PartConfigIndex, build_part_mesh, mat4_from_trs

PARTS = [
    "sspx-cupola-375-1",
    "sspx-expandable-centrifuge-375-1",
    "sspx-expandable-centrifuge-375-2",
    "sspx-observation-25-1",
    "cupola",
    "nfs-panel-deploying-blanket-nautilus-1",
    "nfs-panel-deploying-blanket-copernicus-1",
    "largeSolarPanel",
    "foldingRadLarge",
    "radiator-universal-2",
    "sspx-attach-375-1",
    "sspx-attach-25-1",
    "sspx-airlock-25-1",
]

idx = PartConfigIndex.load()
for pn in PARTS:
    m = build_part_mesh(pn, idx)
    b = m["bounds"]
    print(f"=== {pn} === rest min={[round(x,2) for x in b['min']]} max={[round(x,2) for x in b['max']]} sm={len(m['submeshes'])} anims={len(m['animations'])}")
    # Compute deployed bounds if animations exist
    for a in m["animations"]:
        tracks = a.get("tracks", {})
        print(f"   anim={a['category']}:{a['label']} default_t={a['default_t']} n_tracks={len(tracks)}")
        # Evaluate t=1.0 bounds
        dmin = [1e9, 1e9, 1e9]
        dmax = [-1e9, -1e9, -1e9]
        for idx_sm, sm in enumerate(m["submeshes"]):
            tr = tracks.get(str(idx_sm)) or tracks.get(idx_sm)
            if tr and len(tr) > 0:
                tf = tr[-1]
            else:
                tf = sm.get("base_transform")
            mat = mat4_from_trs((tf[0], tf[1], tf[2]), (tf[3], tf[4], tf[5], tf[6]), (tf[7], tf[8], tf[9])) if tf else None
            pts = sm.get("positions") or []
            for k in range(0, len(pts), 3):
                vx, vy, vz = pts[k], pts[k+1], pts[k+2]
                if mat:
                    x = mat[0][0]*vx + mat[0][1]*vy + mat[0][2]*vz + mat[0][3]
                    y = mat[1][0]*vx + mat[1][1]*vy + mat[1][2]*vz + mat[1][3]
                    z = mat[2][0]*vx + mat[2][1]*vy + mat[2][2]*vz + mat[2][3]
                else:
                    x, y, z = vx, vy, vz
                if x < dmin[0]: dmin[0] = x
                if y < dmin[1]: dmin[1] = y
                if z < dmin[2]: dmin[2] = z
                if x > dmax[0]: dmax[0] = x
                if y > dmax[1]: dmax[1] = y
                if z > dmax[2]: dmax[2] = z
        if dmin[0] < 1e8:
            print(f"   DEPLOYED(t=1) min={[round(x,2) for x in dmin]} max={[round(x,2) for x in dmax]} sz={[round(dmax[i]-dmin[i],2) for i in range(3)]}")
