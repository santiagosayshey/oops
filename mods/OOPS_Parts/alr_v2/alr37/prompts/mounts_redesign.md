# ALR-37 (`oops-alr-375`) Aft Engine Mounts Intentional Redesign & Bulkhead Normal Fix

## Objective
Rebuild the aft underside bulkhead, inner skirt wall, and all 5 switchable engine-mount variants (`1x`, `3x`, `4x`, `5x`, `7x`) of `ALR-37` (`mods/OOPS_Parts/alr_v2/alr37/`) to:
1. Permanently fix the **inverted `+Z` single-sided `AftBulkhead` normal bug** (which made the aft floor invisible from below via Unity backface culling in KSP).
2. Widen `5x` and `7x` outer cluster radius from `1.16 m` to **`1.24 m`** (fixing the `94 mm` bell clip on `1.25 m` `Vector` engines).
3. Upgrade all 5 mounts to the operator-approved matte-black carbon-fibre + brushed-titanium aesthetic matching `alr37_mounts_concept.png` and `alr50_mounts_concept.png`.
4. Re-bake all 4 finish atlases + normal map, re-export `oops-alr-375.mu` and `oops-alr-375.cfg` into `mods/OOPS_Parts/alr_v2/export/GameData/OOPS_Parts/Parts/ALR/`, and prove quality via `.mu` round-trip renders and deterministic checks.

**DO NOT touch live `GameData/`, `saves/`, `.craft`, or git.** Stage all export deliverables strictly in `mods/OOPS_Parts/alr_v2/export/GameData/OOPS_Parts/Parts/ALR/`. Keep the existing outer skirt height (`3.45 m`, `Z = -1.725..+1.725`), 4 legs, leg deployment animation, rigid colliders, mass/fuel/tech specs, and 4 outer finish switchers (`RestockWhite`, `SlateGunmetal`, `MatteThermal`, `SatinTitanium`) intact.

## Mandatory References to Read First
- Approved concept sheet: `mods/OOPS_Parts/alr_v2/renders/mounts/alr37_mounts_concept.png`
- Style baseline: `mods/OOPS_Parts/alr_v2/renders/mounts/alr50_mounts_concept.png`
- ReStock/NFLV quantitative ground truth: `mods/OOPS_Parts/alr_v2/ref/mounts_ground_truth.md` and `mods/OOPS_Parts/alr_v2/ref/ground_truth.md`
- Existing `ALR-37` code: `mods/OOPS_Parts/alr_v2/alr37/` (`kinematics.py`, `collar.py`, `builder.py`, `meshutil.py`, `materials_pbr.py`, `atlas.py`, `export_mu.py`, `export_stages.py`, `test_kinematics.py`)
- Current staged CFG (preserve all verified KSP/B9/ModuleAnimateGeneric/resource blocks): `mods/OOPS_Parts/alr_v2/export/GameData/OOPS_Parts/Parts/ALR/oops-alr-375.cfg`

## Critical Bug Fix — `AftBulkhead` Normal Orientation
- Previous root cause: `alr37/collar.py` built `AftBulkhead` as a 0-thickness open single-sided disc revolved at `z = +0.100`, and `alr37/meshutil.py:to_object()` ran `bmesh.ops.recalc_face_normals()` which flipped all 48 triangles to **`+Z` (upward = Unity `+Y`)**.
- Required fix:
  - Build `AftBulkhead` and every `MountPlate_*` sub-mesh as **closed thick 3D solids** (`>= 40 mm` structural bulkhead slab thickness, recessed inside the `100 mm` aft skirt cavity, with outward manifold normals so the exposed bottom surface faces strictly **`-Z` Blender = `-Y` Unity**).
  - Add an automated downward-normal check (both in Blender export and in `test_kinematics.py` parsing the exported `oops-alr-375.mu` via `tools/mu_parser.py` / binary mesh check) asserting that the bottom-most faces of `AftBulkhead` and every `MountPlate_*` have `normal.y < -0.9` in Unity (`normal.z < -0.9` in Blender) and zero open single-sided aft discs!

## Visual & Material Art Direction (Operator-Locked — Strictly Enforced)
- **Palette:** Unified monochrome aerospace hardware matching `ALR-50`:
  - **Matte black carbon-fibre / dark-slate composite** recessed bay floor & tiled/riveted TPS bulkhead panels (`RGB ~42–56`, Smoothness Alpha `~30–48/255`, subtle weave/panel relief + baked crevice AO).
  - **Brushed machined titanium trim** (cool satin metallic grey-silver `RGB ~148–172`, Smoothness Alpha `~115–155/255`, crisp burnished chamfers `~175–190`) on stepped beveled circular engine cups, heavy radial blast-divider shear webs, perimeter bolt flange, and central sump hub.
  - **Dark gunmetal waffle-ribbed inner skirt wall** (dense vertical stringers + hoop stiffeners inside the `100 mm` aft recess, `RGB ~74–104`, Smoothness Alpha `~95–135/255`).
  - **STRICTLY ZERO orange/copper domes and ZERO gold/amber MLI foil anywhere.**
  - Across all 4 outer finishes, the outer skirt and legs switch finish as before while the recessed aft bay keeps its crisp matte-black carbon-fibre + brushed-titanium aesthetic.
- **Real 3D Relief:**
  - Deep stepped beveled circular titanium engine cups (`50–70 mm` vertical relief, bolted flange collars with machined bolt heads, dark shadowed cup interior).
  - Heavy radial compartmentalized shear webs (`50–75 mm` deep flanged beams linking waffle inner skirt to central thrust bay/hub) + subtle dark metallic propellant manifold stubs.

## Engine Mount Roster & Exact Node Coordinates
Fix `export_stages.py` / `export_mu.py` so the generated `oops-alr-375.cfg` natively emits **zero-underscore** node IDs (`eng1a`, `eng3a..c`, `eng4a..d`, `eng5a..e`, `eng7a..g`) matching `B9PartSwitch` `node = eng...` and `transform = MountPlate_...` 1-to-1. Keep `node_stack_top` (`Y = +1.725`), `node_stack_bottom` (`Y = -1.725`), and engine attach plane (`Y = -1.650`, or flush with stepped titanium cup lip — keep consistent with `node_stack_eng*` and verify no float/clip).
1. `1x` (`MountPlate_1x`, `eng1a`, `size 3`, `r = 0.0`): massive bolted brushed-titanium `3.75 m` central thrust ring + 4 heavy radial box-section titanium webs + dense waffle inner skirt over matte black carbon-fibre tiled TPS floor.
2. `3x` (`MountPlate_3x`, `eng3a..c`, `size 2`, `r = 0.960 m`, `120°`): 3-spoke Y-beam brushed-titanium shear webs + 3 wide `1.875 m`-class deep beveled circular titanium cups (`chord = 1.663 m`, fits `Cheetah`/`Bobcat`/`Pavonis`/`Vector`/`Skipper`) + central bolted titanium/carbon sump cap.
3. `4x` (`MountPlate_4x`, `eng4a..d`, `size 2`, `r = 1.060 m`, `45°`): heavy cruciform X-beam brushed-titanium shear webs + 4 wide `1.875 m`-class deep beveled circular titanium cups (`chord = 1.499 m`, fits `Vector`/`Wolfhound`/`Cheetah`/`Poodle TwoBell`) + central machined matte-carbon/titanium domed sump hub (NO orange).
4. `5x` (`MountPlate_5x`, `eng5a..e`, `size 1`, center + `4` @ `r = 1.240 m` cardinal): fixes previous `Vector` clip (`1.240 m > 1.214 m` Vector bell)! 4 heavy radial blast-divider webs linking waffle skirt to reinforced central bay + 5 deep stepped beveled circular titanium cups over matte black carbon-fibre tiled floor.
5. `7x` (`MountPlate_7x`, `eng7a..g`, `size 1`, center + `6` @ `r = 1.240 m` hex): fixes previous `Vector` clip (`chord = 1.240 m > 1.214 m` Vector bell)! 6 radial brushed-titanium shear webs + 7 deep stepped beveled circular titanium cups over matte black carbon-fibre tiled floor.

## Deterministic Verification & Deliverables (All Mandatory)
1. **Pure-Python tests (`alr37/test_kinematics.py`):**
   - Verify updated radii (`3x=0.96`, `4x=1.06`, `5x=1.24`, `7x=1.24`), `Vector` (`1.214 m` OD) clearance on `5x`/`7x`, `0` collisions, `>= 2 mm` clearances.
   - Add an explicit `.mu` downward-normal audit verifying `AftBulkhead` and all 5 `MountPlate_*` bottom surfaces face strictly downward (`Unity -Y`, zero inverted `+Y` aft bulkhead triangles!).
   - Run `.venv/bin/python mods/OOPS_Parts/alr_v2/alr37/test_kinematics.py` -> PASS.
2. **Cycles Bake & `.mu` Export:**
   - Non-overlapping 2D UVs, continuous vertices (`EDGE_SPLIT ~34°` on hard metal), real Cycles AO + detail baked into all 4 `2048x2048` `_DIFF.png` (`_SpecColor = 0.7529`, `_Shininess = 0.30`) and OpenGL `+Y` `alr37_NRM.png` (`t_bump.type = True`).
   - Stage `oops-alr-375.mu`, `oops-alr-375.cfg`, and all 5 PNGs in `mods/OOPS_Parts/alr_v2/export/GameData/OOPS_Parts/Parts/ALR/`.
   - Run `.venv/bin/python tools/mu_parser.py --mu mods/OOPS_Parts/alr_v2/export/GameData/OOPS_Parts/Parts/ALR/oops-alr-375.mu` -> `0` errors.
3. **Round-Trip Visual QA Sheets (rendered from the RE-IMPORTED `.mu` + baked PNGs in Blender Cycles CPU, WITH backface culling enabled/verified so any normal inversion would visibly disappear!):**
   - `mods/OOPS_Parts/alr_v2/alr37/out/mounts_roundtrip_grid.png`: Left = large 3/4 underside hero of `5x` (`1+4`) showing solid matte-black carbon-fibre bulkhead, waffle inner skirt, 4 blast webs, 5 brushed-titanium beveled cups; Right = 2x2 crisp bottom orthos of `1x`, `3x`, `4x`, `7x`.
   - `mods/OOPS_Parts/alr_v2/alr37/out/parity_roundtrip_sheet.png`: Side-by-side re-imported `oops-alr-375.mu` next to live ReStock `3.75 m` tank & `EP-37` (confirming ReStock parity, solid visible aft bulkhead from underneath, intact legs/collars).

Run each Blender build/bake/render once per meaningful change. When done, summarize exact metrics (`test_kinematics`, `mu_parser`, downward-normal verification, exported file sizes, and render paths).
