# ALR-25 Visual Simplification — Match ALR-37 ("Perfect") Style Baseline

## Operator Feedback
The operator inspected all three `.mu` round-trip mount grids side-by-side:
- **`ALR-37` (`mods/OOPS_Parts/alr_v2/alr37/out/mounts_roundtrip_grid.png`) is PERFECT.**
- **`ALR-25` has "too much going on"** — simplify `ALR-25`'s aft bay and all 4 mount variants (`1x`, `2x`, `3x`, `4x`) so they read as an exact, clean, restrained sibling of `ALR-37`.

## Mandatory Gold-Standard Reference to Inspect First
Read BOTH of these before editing a single line:
- Visual gold standard: `mods/OOPS_Parts/alr_v2/alr37/out/mounts_roundtrip_grid.png`
- Code & shader gold standard: `mods/OOPS_Parts/alr_v2/alr37/mounts.py` and `mods/OOPS_Parts/alr_v2/alr37/materials_pbr.py`

## Exact Surgical Simplifications (Do Every One)
1. **Clear the floor & bays (restore quiet dark negative space like `ALR-37`):**
   - Remove ALL ~24–32 raised radial floor stringers/ribs, the concentric mid-ring, and ALL curved feedline pipes/manifolds from the recessed aft bay across `1x`, `2x`, `3x`, and `4x`.
   - Keep ONLY `ALR-37`'s quiet, recessed matte-charcoal tiled TPS floor with faint, low-contrast tile seams (`RGB ~42–52`, Smoothness `~32–44/255`).
2. **Match `ALR-37`'s clean single-rim cups (remove thick pale collars & diagonal twill bottoms):**
   - Replace the oversized two-step pale collars and patterned diagonal-twill cup interiors with `ALR-37`'s exact cup silhouette: **ONE narrow subdued mid-grey brushed-titanium beveled collar** (with subtle low-contrast bolts) tapering smoothly into a **deep, quiet dark smooth concave dish** (no inner bright ring, no busy twill pattern inside the cup!).
   - Slim the cup outer diameters slightly on `3x` and `4x` (keeping exact `node_stack_eng*` centers `r=0.58/0.64/0.70 m` and `Y=-0.994` untouched!) so generous dark-charcoal bay margin breathes around every cup just like `ALR-37`.
3. **Simplify framing to `ALR-37`'s 1-level thin straight radial spokes:**
   - `1x`: 1 clean bolted central titanium ring + **4 thin straight radial spokes** (`+`, reducing from 8 spokes to 4 — mirror `ALR-37 1x`).
   - `2x`: clean straight single transverse beam connecting the 2 cups & outer flange via a small quiet dark-charcoal/titanium center hub (remove the heavy double-chord flared H-frame and pipes).
   - `3x`: 3 thin straight 120° Y-spokes + small quiet matte-charcoal center hub (mirror `ALR-37 3x`).
   - `4x`: 4 thin straight cruciform spokes + small quiet matte-charcoal domed center hub (mirror `ALR-37 4x`).
4. **Match `ALR-37`'s subdued mid-grey titanium metal value & quiet inner skirt:**
   - Tone down bright chalky pale-silver webs, cup collars, and outer aft flange to `ALR-37`'s restrained, slightly darker satin mid-grey brushed titanium (`alr37/materials_pbr.py`).
   - Keep the inner skirt wall dark gunmetal and understated like `ALR-37` (no bright cluttered perimeter hardware). Zero orange/gold anywhere.

## Keep Untouched
- Outer `2.00 m` tank, 4/3/6 legs, deployment animation, rigid colliders, `node_stack_eng1a`..`eng4d` coordinates, `stackSymmetry`, and all 4 outer finish switchers (`RestockWhite`, `SlateGunmetal`, `MatteThermal`, `SatinTitanium`).
- Closed manifold 3D solids (`>= 20 mm` floor thickness, `0` upward-facing underside ray hits, `>= 2 mm` clearances, `0` coplanar faces).

## Bake, Export & Verification
- Re-bake all 4 `2048x2048` `_DIFF.png` + `alr25_NRM.png` and stage updated `oops-alr-250.mu`, `oops-alr-250.cfg`, and all 5 PNGs in `mods/OOPS_Parts/alr_v2/export/GameData/OOPS_Parts/Parts/ALR/`.
- Run `.venv/bin/python mods/OOPS_Parts/alr_v2/alr25/test_kinematics.py` -> PASS (including `.mu` downward-normal audit).
- Run `.venv/bin/python tools/mu_parser.py --mu mods/OOPS_Parts/alr_v2/export/GameData/OOPS_Parts/Parts/ALR/oops-alr-250.mu` -> `0` errors.
- Re-render `mods/OOPS_Parts/alr_v2/alr25/out/mounts_roundtrip_grid.png` from the re-imported `.mu` for independent Photo Analyst comparison next to `alr37/out/mounts_roundtrip_grid.png`.

**DO NOT touch live `GameData/`, `saves/`, `.craft`, or git.**
