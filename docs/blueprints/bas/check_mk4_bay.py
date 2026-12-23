#!/usr/bin/env python3
"""Measure exact internal cargo hold clearance of CRG-240 (mk4cargo-1) from .mu mesh."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from tools.mu_parser import PartConfigIndex, build_part_mesh

idx = PartConfigIndex.load()
m = build_part_mesh("mk4cargo-1", idx)
print(f"mk4cargo-1 bounds: min={[round(x,3) for x in m['bounds']['min']]} max={[round(x,3) for x in m['bounds']['max']]}")
for sm in m["submeshes"]:
    pts = sm.get("positions") or []
    xs = pts[0::3]; ys = pts[1::3]; zs = pts[2::3]
    if not xs: continue
    print(f"  sm={sm['name']:28s} X=[{min(xs):+.2f},{max(xs):+.2f}] Y=[{min(ys):+.2f},{max(ys):+.2f}] Z=[{min(zs):+.2f},{max(zs):+.2f}]")
