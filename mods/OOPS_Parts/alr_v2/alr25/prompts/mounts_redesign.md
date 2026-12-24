# ALR-25 (`oops-alr-250`) Aft Engine Mounts Intentional Redesign

## Objective
Rebuild the aft underside bulkhead, inner skirt wall, and all 4 switchable engine-mount variants (`1x`, `2x`, `3x`, `4x`) of `ALR-25` (`mods/OOPS_Parts/alr_v2/alr25/`) to match the operator-approved matte-black carbon-fibre + brushed-titanium aesthetic, re-bake all 4 finish atlases + normal map, re-export `oops-alr-250.mu` and `oops-alr-250.cfg` cleanly into `mods/OOPS_Parts/alr_v2/export/GameData/OOPS_Parts/Parts/ALR/`, and prove quality via `.mu` round-trip renders and deterministic checks.

**DO NOT touch live `GameData/`, `saves/`, `.craft`, or git.** Stage all export deliverables strictly in `mods/OOPS_Parts/alr_v2/export/GameData/OOPS_Parts/Parts/ALR/`. Keep the existing outer skirt height (`2.00 m`, `Z = -1.0..+1.0`), 4 legs, leg deployment animation, rigid colliders, mass/fuel/tech specs, and 4 outer finish switchers (`RestockWhite`, `SlateGunmetal`, `MatteThermal`, `SatinTitanium`) intact.

## Mandatory References to Read First
- Approved concept sheet: `mods/OOPS_Parts/alr_v2/renders/mounts/alr25_mounts_concept.png`
- Style baseline: `mods/OOPS_Parts/alr_v2/renders/mounts/alr50_mounts_concept.png`
- ReStock/NFLV quantitative ground truth: `mods/OOPS_Parts/alr_v2/ref/mounts_ground_truth.md` and `mods/OOPS_Parts/alr_v2/ref/ground_truth.md`
- Existing `ALR-25` code: `mods/OOPS_Parts/alr_v2/alr25/` (`kinematics.py`, `collar.py`, `pieces.py`, `materials_pbr.py`, `panel_maps.py`, `export_mu.py`, `test_kinematics.py`)
- Current staged CFG (preserve all verified KSP/B9/ModuleAnimateGeneric/resource blocks): `mods/OOPS_Parts/alr_v2/export/GameData/OOPS_Parts/Parts/ALR/oops-alr-250.cfg`

## Visual & Material Art Direction (Operator-Locked — Strictly Enforced)
- **Palette:** Unified monochrome aerospace hardware matching `ALR-50`:
  - **Matte black carbon-fibre / dark-slate composite** recessed bay floor & segmented/tiled TPS bulkhead plates (`RGB ~42–56`, Smoothness Alpha `~30–48/255`, subtle composite weave/panel seams + baked AO in crevices).
  - **Brushed machined titanium trim** (cool satin metallic grey-silver `RGB ~148–172`, Smoothness Alpha `~115–155/255`, crisp burnished chamfers `~175–190`) on stepped bolted circular engine cups, radial thrust webs/baffles, perimeter bolt ring, and central sump cap.
  - **Dark gunmetal structural recesses & vertical inner-skirt stringers** (`RGB ~74–104`, Smoothness Alpha `~95–135/255`).
  - **STRICTLY ZERO orange/copper domes and ZERO gold/amber MLI foil anywhere.**
  - Across all 4 outer finishes (`RestockWhite`, `SlateGunmetal`, `MatteThermal`, `SatinTitanium`), the outer skirt and leg fairings switch finish as before, while the recessed aft engine bay keeps its crisp matte-black carbon-fibre + brushed-titanium look.
- **Real 3D Relief (no flat discs or floating washer rings):**
  - Sculpted recessed inner skirt wall with vertical stringers and bolted aft perimeter lip.
  - True `30–45 mm` stepped bolted circular engine cups (`12–16` machined bolt heads/lug recesses per collar, shadowed cup interior, continuous smooth vertices, `EDGE_SPLIT ~34°`).
  - Structural radial thrust webs (`25–40 mm` deep box/flanged beams linking inner skirt to hub/cups) with chamfered edges and subtle dark metallic propellant feedline stubs.
  - All bulkhead & mount geometry MUST be **closed thick 3D solids** (`>= 20 mm` structural floor thickness, zero 0-thickness open sheets, `>= 2 mm` clearances, zero coplanar overlapping faces).

## Engine Mount Roster & Exact Node Coordinates
Fix `export_mu.py` so the generated `oops-alr-250.cfg` natively emits **zero-underscore** node IDs (`eng1a`, `eng2a..b`, `eng3a..c`, `eng4a..d`) — never underscored `eng2_1` — matching `B9PartSwitch` `node = eng...` and `transform = MountPlate_...` 1-to-1. Keep `node_stack_top = 0.0, 1.0, 0.0` and `node_stack_bottom = 0.0, -1.0, 0.0` unchanged; seat engine mount cup mating faces cleanly at `Y_node = -0.994` (Unity) / `Z = -0.994` (Blender) so engines mount flush against the titanium cup lip with zero floating gap or recess clipping.
1. `1x` (`MountPlate_1x`, `eng1a`, `size 2`, `r = 0.0`): large central bolted brushed-titanium gimbal collar (`R_outer ~ 0.62 m`, `R_inner ~ 0.44 m`) + 4 crisp cruciform radial titanium thrust webs over matte black carbon-fibre segmented floor + vertical inner-skirt stringers.
2. `2x` (`MountPlate_2x`, `eng2a..b`, `size 1`, `r = 0.580 m`, `±X`): heavy transverse brushed-titanium spine beam + 2 stepped bolted circular titanium cups (`OD <= 1.15 m`, fits `Hecate 1.06 m`, `Cheetah 1.06 m`, `Terrier`, `Swivel`) + central bolted titanium/carbon sump hub + dark metallic feedlines.
3. `3x` (`MountPlate_3x`, `eng3a..c`, `size 1`, `r = 0.640 m`, `120°` at `90°/210°/330°` or existing symmetry phase): 3-spoke Y-frame brushed-titanium thrust web + 3 stepped beveled titanium cups (`chord = 1.109 m`, fits `Hecate`/`Cheetah`/`Terrier`/`Sphinx`) + central bolted titanium sump hub.
4. `4x` (`MountPlate_4x`, `eng4a..d`, `size 1`, `r = 0.700 m`, `45°` diagonals): X-frame cruciform brushed-titanium thrust webs + 4 recessed bolted titanium lander cups (`chord = 0.990 m`, fits `Terrier`/`Pug`/`Sphinx`/`Spark`/`Swivel`) + central machined matte-carbon/titanium domed sump cap.

## Deterministic Verification & Deliverables (All Mandatory)
1. **Pure-Python tests (`alr25/test_kinematics.py`):**
   - Update cluster radii/clearances and verify real engine-bell fit (`Hecate`/`Cheetah`/`Terrier`/`Sphinx`) + `0` inter-cup or skirt-wall collisions.
   - Add a **downward-normal verification test** asserting that exported `AftBulkhead` and `MountPlate_*` downward-facing underside surfaces in `oops-alr-250.mu` have downward normals (`Unity -Y` / `Blender -Z`) and zero inverted single-sided aft sheets.
   - Run `.venv/bin/python mods/OOPS_Parts/alr_v2/alr25/test_kinematics.py` -> PASS.
2. **Cycles Bake & `.mu` Export:**
   - Unwrap non-overlapping 2D UVs for the new mount/bulkhead/inner-skirt meshes (preserve crisp texel density across legs and aft bay).
   - Bake real Cycles AO + detail into all 4 `2048x2048` `_DIFF.png` (Smoothness in Alpha, `_SpecColor = 0.7529`, `_Shininess = 0.30`) and OpenGL `+Y` `alr25_NRM.png` (`t_bump.type = True`).
   - Export `oops-alr-250.mu` and `oops-alr-250.cfg` into `mods/OOPS_Parts/alr_v2/export/GameData/OOPS_Parts/Parts/ALR/`.
   - Run `.venv/bin/python tools/mu_parser.py --mu mods/OOPS_Parts/alr_v2/export/GameData/OOPS_Parts/Parts/ALR/oops-alr-250.mu` -> `0` errors.
3. **Round-Trip Visual QA Sheets (rendered from the RE-IMPORTED `.mu` + baked PNGs in Blender Cycles CPU):**
   - `mods/OOPS_Parts/alr_v2/alr25/out/mounts_roundtrip_grid.png`: Left = large 3/4 underside hero of `4x` showing real 3D relief, carbon-fibre bays, brushed titanium cups/webs, waffle/ribbed inner skirt; Right = 2x2 crisp bottom orthographic views of `1x`, `2x`, `3x`, `4x` with node-center crosshairs verified clean.
   - `mods/OOPS_Parts/alr_v2/alr25/out/parity_roundtrip_sheet.png`: Side-by-side re-imported `oops-alr-250.mu` next to live ReStock `2.5 m` tank & `EP-25` (confirming ReStock white/gunmetal/matte-carbon value parity, intact legs/collars, and zero shader/normal defects).

Run each Blender build/bake/render once per meaningful change (no wasteful reruns). When done, summarize exact metrics (`test_kinematics`, `mu_parser`, normal check, exported file sizes, and render paths).
