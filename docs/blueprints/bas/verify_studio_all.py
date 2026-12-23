#!/usr/bin/env python3
"""Verify Mission Control V5 /studio discovers and loads bas_assembled + all 15 bas_mod_* blueprints."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from tools.blueprint import render_html
from tools.studio_server import StudioState

st = StudioState()
drafts = {d["id"]: d for d in st.list_drafts()}

expected = [
    "bas_assembled",
    "bas_mod_1_core",
    "bas_mod_2a_hab_eclss",
    "bas_mod_2lp_snacks_port",
    "bas_mod_2ls_snacks_stbd",
    "bas_mod_2b_centrifuge_berth",
    "bas_mod_3a_science_comms",
    "bas_mod_3b_airlock_erv",
    "bas_mod_4p1_truss_port_inboard",
    "bas_mod_4p2_truss_port_solar",
    "bas_mod_4s1_truss_stbd_inboard",
    "bas_mod_4s2_truss_stbd_solar",
    "bas_mod_5_depot_spine",
    "bas_mod_6a_depot_lfo",
    "bas_mod_6b_depot_lh2",
    "bas_mod_6c_depot_ch4",
]

missing = [eid for eid in expected if eid not in drafts]
print(f"Studio /api/drafts discovered {len(expected) - len(missing)}/{len(expected)} B.A.S. blueprints (missing: {missing})")

for eid in expected:
    d = st.get_draft(eid)
    assert d is not None, f"get_draft({eid}) returned None"
    m = d["metrics"]
    print(f"  [OK] {eid:32s} | parts={m['part_count']:3d} | dry={m['dry_mass_t']:6.2f}t | wet={m['wet_mass_t']:6.2f}t | com_wet={m['com_wet']}")

# Verify SVG 2D HTML renderer succeeds in-memory for bas_assembled
import json
spec_asm = json.loads((ROOT / "docs/blueprints/bas_assembled.json").read_text(encoding="utf-8"))
html = render_html(spec_asm)
print(f"SVG 2D render_html(bas_assembled): {len(html):,} bytes OK")
