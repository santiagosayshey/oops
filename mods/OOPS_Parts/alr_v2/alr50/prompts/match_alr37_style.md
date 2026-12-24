# ALR-50 Visual Simplification — Match ALR-37 ("Perfect") Style Baseline

## Operator Feedback
The operator inspected all three `.mu` round-trip mount grids side-by-side:
- **`ALR-37` (`mods/OOPS_Parts/alr_v2/alr37/out/mounts_roundtrip_grid.png`) is PERFECT.**
- **`ALR-50` has "too much going on"** — simplify `ALR-50`'s aft bay and all 5 mount variants (`1x`, `4x`, `5x`, `7x`, `9x`) so they read as an exact, clean, restrained 5.0 m sibling of `ALR-37`, while keeping EVERY functional upgrade we just built (`5.55 m @ 45°` legs, `7x r = 1.720 m` Fuji clearance, `LH2O`/`LH2` + `ModuleCryoTank`).

## Mandatory Gold-Standard Reference & Files to Inspect First
Read ALL of these before editing a single line:
- Visual gold standard (`ALR-37` "perfect"): `mods/OOPS_Parts/alr_v2/alr37/out/mounts_roundtrip_grid.png`
- Code & shader gold standard: `mods/OOPS_Parts/alr_v2/alr37/mounts.py` and `mods/OOPS_Parts/alr_v2/alr37/materials_pbr.py`
- Current `ALR-50` busy render (before simplification): `mods/OOPS_Parts/alr_v2/alr50/out/mounts_roundtrip_grid.png`
- Existing `ALR-50` workspace files: `mods/OOPS_Parts/alr_v2/alr50/` (`kinematics.py`, `collar.py`, `materials_pbr.py`, `detail_maps.py`, `uv_layout.py`, `bake_phase3.py`, `export_mu.py`, `render_phase3_roundtrip.py`, `test_kinematics.py`)

## Exact Surgical Simplifications (Do Every One)
1. **Eliminate double-ring bullseye cups -> match `ALR-37`'s clean single-rim cups:**
   - Replace EVERY double concentric bright-ring cup across `1x`, `4x`, `5x`, `7x`, and `9x` (previously 18 bright rings on `9x`!) with `ALR-37`'s clean single-rim profile: **ONE narrow subdued mid-grey brushed-titanium beveled collar** (with subtle low-contrast bolts) fading smoothly into a **deep, quiet dark smooth concave recess** (ZERO bright inner ring!).
   - Slim cup outer diameters slightly on `4x`, `7x`, and `9x` (keeping exact `node_stack_eng*` centers untouched, including `4x r=1.38`, `5x r=1.62`, `7x r=1.72`, `9x r=1.78`!) so generous dark-charcoal negative space breathes cleanly between cups and the outer rim just like `ALR-37`.
2. **Remove the toothed perimeter & inner skirt clutter:**
   - Remove the bright inner perimeter ring AND all ~32–48 short bright radial gusset teeth lining the inner skirt wall on every variant.
   - Replace with `ALR-37`'s clean, recessed dark-gunmetal inner skirt wall (quiet, low-contrast vertical ribs tucked smoothly into shadow) framed by ONE clean continuous subdued mid-grey aft outer flange.
   - Keep the recessed bulkhead floor quiet like `ALR-37`: low-contrast matte-charcoal faint tile seams (`RGB ~42–52`, Smoothness `~32–44/255`), zero high-contrast floor grid noise.
3. **Simplify framing to `ALR-37`'s 1-level thin straight radial spokes & quiet hubs:**
   - `1x`: **1 single clean bolted central titanium ring + 4 clean thin straight radial spokes** (`+` — remove the double giant concentric rings, drop 8 spokes -> 4, remove the bright center cap; mirror `ALR-37 1x`!).
   - `4x`: 4 clean thin straight cruciform radial spokes + **quiet matte-charcoal domed center hub** (REMOVE the bright bolted center sump and curved feedline pipes — mirror `ALR-37 4x`!).
   - `5x`: **REMOVE the jarring square center box** — use `ALR-37 5x`'s exact clean circular center cup + 4 thin straight radial spokes!
   - `7x` (`r = 1.720 m`): clean circular center cup + 6 thin straight radial spokes (mirror `ALR-37 7x`!).
   - `9x` Octaweb (`r = 1.780 m`): clean circular center cup + 8 thin straight radial Octaweb spokes linking center ring cleanly to the outer flange — clean, architectural, zero double-ring target clutter or perimeter teeth!
4. **Match `ALR-37`'s subdued mid-grey titanium metal value:**
   - Tone down bright pale-silver titanium on webs, cup rims, and aft flange to `ALR-37`'s restrained satin mid-grey brushed titanium (`alr37/materials_pbr.py`). Zero orange/gold anywhere.

## Keep 100% Untouched
- Lengthened `5.55 m @ 45°` legs (`3.69 m` engine clearance, `+1.02 m` upper-tank tuck), actuators, footpads, animations, rigid colliders.
- All engine-node coordinates (`1x r=0`, `4x r=1.38`, `5x r=1.62`, **`7x r=1.72`**, `9x r=1.78`), zero-underscore IDs, `stackSymmetry`, **`LH2O` + `LH2` subtypes + `ModuleCryoTank`**, and all 4 outer finish switchers (`RestockWhite`, `SlateGunmetal`, `MatteThermal`, `SatinTitanium`).
- Closed manifold 3D solids (`0` back-face ray hits from below, `0` open edges, `>= 2 mm` clearances, `0` coplanar faces).

## Bake, Export & Verification
- Re-bake all 4 `2048x2048` `_DIFF.png` + `alr50_NRM.png` and stage updated `oops-alr-500.mu`, `oops-alr-500.cfg`, and all 5 PNGs in `mods/OOPS_Parts/alr_v2/export/GameData/OOPS_Parts/Parts/ALR/`.
- Run `.venv/bin/python mods/OOPS_Parts/alr_v2/alr50/test_kinematics.py` -> PASS (including `7x Fuji` clearance + `.mu` downward-normal ray-cast check).
- Run `.venv/bin/python tools/mu_parser.py --mu mods/OOPS_Parts/alr_v2/export/GameData/OOPS_Parts/Parts/ALR/oops-alr-500.mu` -> `0` errors.
- Re-render `mods/OOPS_Parts/alr_v2/alr50/out/mounts_roundtrip_grid.png` from the re-imported `.mu` for independent Photo Analyst comparison next to `alr37/out/mounts_roundtrip_grid.png`.

**DO NOT touch live `GameData/`, `saves/`, `.craft`, or git.**
