# ALR-50 (`oops-alr-500`) Octaweb Engine Mounts Redesign & Longer Legs (`5.55 m @ 45°`)

## Objective
Execute two operator-approved upgrades on `ALR-50` (`mods/OOPS_Parts/alr_v2/alr50/`):
1. **Lengthened Landing Legs (Option A):** Keep the existing `H_TANK = 4.93 m` skirt (`Z = -2.465..+2.465`, unchanged fuel/mass class), lengthen the primary leg blade from `4.25 m` to **`5.55 m`** (stowed nose tucks `+1.02 m` cleanly onto the lower side of a standard `5.0 m` `R = 2.50 m` tank above `Z = +2.465` — same conformal tucking pattern as `ALR-37`), and adjust deployed stance angle from `48°` to **`45°`** -> achieves **`~3.68 m`** ground clearance below the aft bulkhead (`~3.60 m` below aft lip) and **`~12.4–12.6 m`** stance diameter, clearing every `1.25–2.5 m` booster cluster (`Mainsail Full 2.98 m`, `Porpoise 3.12 m`, `Ocelot 3.22 m`, `Orca 3.29 m`, `Mastodon Full 3.34 m`, `Allosaur 3.54 m`, `Lynx 3.57 m`).
2. **Intentional Heavy Booster Octaweb/Cluster Engine Mounts:** Rebuild `AftBulkhead`, heavy waffle-ribbed inner skirt, and the **5** switchable engine-mount variants (`1x`, `4x`, `5x`, `7x`, `9x` Octaweb — **dropping cramped `13x`**) matching `alr50_mounts_concept.png`, **EXCEPT replacing the orange center dome in `4x QUAD` with a matte black carbon-fibre + brushed titanium domed sump hub (STRICTLY ZERO orange/gold anywhere!)**.
3. Re-bake all 4 finish atlases + normal map (with clean un-stretched UVs on the lengthened `5.55 m` blade + new mounts), re-export `oops-alr-500.mu` and `oops-alr-500.cfg` into `mods/OOPS_Parts/alr_v2/export/GameData/OOPS_Parts/Parts/ALR/`, and prove quality via kinematic sweep GIF + `.mu` round-trip renders + deterministic checks.

**DO NOT touch live `GameData/`, `saves/`, `.craft`, or git.** Stage all export deliverables strictly in `mods/OOPS_Parts/alr_v2/export/GameData/OOPS_Parts/Parts/ALR/`. Preserve all 4 outer finish switchers (`RestockWhite`, `SlateGunmetal`, `MatteThermal`, `SatinTitanium`), `ModuleAnimateGeneric` (`allowDeployLimit = true`), rigid animated colliders, and verified CFG parameters.

## Mandatory References to Read First
- Approved concept sheet: `mods/OOPS_Parts/alr_v2/renders/mounts/alr50_mounts_concept.png` (NOTE: override `4x QUAD` orange center dome -> matte black carbon-fibre + brushed titanium dome!)
- ReStock/NFLV quantitative ground truth: `mods/OOPS_Parts/alr_v2/ref/mounts_ground_truth.md` and `mods/OOPS_Parts/alr_v2/ref/ground_truth.md`
- Existing `ALR-50` code: `mods/OOPS_Parts/alr_v2/alr50/` (`kinematics.py`, `collar.py`, `primary_leg.py`, `actuator.py`, `footpad.py`, `builder.py`, `materials_pbr.py`, `detail_maps.py`, `uv_layout.py`, `uv_pack.py`, `bake_phase3.py`, `export_mu.py`, `test_kinematics.py`)
- Reference upper-tank tuck implementation: `mods/OOPS_Parts/alr_v2/alr37/kinematics.py` & `alr37/primary_leg.py` (for clean conformal fairing clearance above `Z_TOP`)
- Current staged CFG (preserve all verified blocks): `mods/OOPS_Parts/alr_v2/export/GameData/OOPS_Parts/Parts/ALR/oops-alr-500.cfg`

## Part 1: Lengthened Legs Kinematics & Mechanics (`5.55 m @ 45°`)
- Keep `H_TANK = 4.93 m` (`Z_AFT = -2.465`, `Z_TOP = +2.465`, `R_TANK = 2.50 m`, `R_HINGE = 2.40 m`, `Z_HINGE = Z_AFT + 0.40 = -2.065`).
- Set primary leg length `L_LEG = 5.55 m` (stowed nose reaches `Z ≈ +3.485 m`, tucking `+1.02 m` cleanly above `Z_TOP` along a standard `R = 2.50 m` upper tank cylinder with `>= 4–8 mm` radial clearance so the conformal nose fairing hugs a ReStock `5 m` tank without clipping or floating).
- Set deployed leg angle to **`45.0°`** from vertical -> `DropAft >= 3.58 m`, `DropBulkhead >= 3.66 m`, stance diameter `~12.4–12.6 m`.
- Re-solve the telescopic hydraulic/pneumatic actuator upper anchor, cylinder length, rod stroke (nested stages with positive overlap >= 15% of cylinder length at full extension and zero bottoming/poke-through when stowed), footpad leveling hinge angle (`0°` flat on ground at `45°` deploy), and rigid animated colliders (`Col_Leg_*`, `Col_Foot_*`, `Col_Act_*`).
- Update `uv_layout.py` / `detail_maps.py` so the lengthened `5.55 m` blade keeps crisp proportional panel seams, TPS tile scale, and rivets (zero UV stretching!).

## Part 2: Heavy Booster Octaweb / Cluster Engine Mounts
- **Visual Palette (Operator-Locked — Strictly Enforced):**
  - **Matte black carbon-fibre / dark-slate tiled TPS floor** (`RGB ~42–56`, Smoothness Alpha `~30–48/255`, crisp panel/tile grooves + baked crevice AO).
  - **Brushed machined titanium trim** (`RGB ~148–172`, Smoothness Alpha `~115–155/255`, burnished chamfers `~175–190`) on deep stepped bolted circular gimbal cups (`65–95 mm` depth), heavy radial Octaweb blast-divider baffles (`80–100 mm` deep flanged structural webs), perimeter bolt flange, and central sump hub.
  - **Dark gunmetal heavy waffle-ribbed inner skirt wall** (`R_in = 2.43 m`, dense vertical buttress stringers + hoop stiffeners, `RGB ~74–104`, Smoothness Alpha `~95–135/255`).
  - **STRICTLY ZERO orange/copper tank domes and ZERO gold/amber MLI foil anywhere** (including `4x QUAD` center dome -> matte black carbon-fibre + brushed titanium domed sump cap + dark metallic curved feedlines!).
- **Closed Solid 3D Geometry:** Rebuild `AftBulkhead` and all 5 `MountPlate_*` variants as thick closed 3D solids (`>= 45 mm` bulkhead thickness, zero open single-sided discs or open V-rings) with verified downward `-Z` (`Unity -Y`) normals.
- **Engine Mount Roster & Exact Node Coordinates** (fix `export_mu.py` so generated `oops-alr-500.cfg` natively emits **zero-underscore** node IDs `eng1a`, `eng4a..d`, `eng5a..e`, `eng7a..g`, `eng9a..i`, drops `13x`, and removes any broken `stackSymmetry` lines):
  1. `1x` (`MountPlate_1x`, `eng1a`, `size 4`, `r = 0.0`): massive bolted brushed-titanium `5.0 m` thrust ring + 8 radial Octaweb shear webs + heavy waffle inner skirt over matte black carbon-fibre tiled TPS floor.
  2. `4x` (`MountPlate_4x`, `eng4a..d`, `size 2`, `r = 1.380 m`, `45°`): SLS `NR-L2` heavy quad — 4 deep beveled circular titanium engine wells (`chord = 1.952 m`, `OD <= 2.10 m`, fits `4× Mainsail`/`Ocelot`/`Orca`/`Skipper`/`Boar`) in matte black carbon-fibre tiled TPS floor framing a recessed **matte black carbon-fibre / brushed titanium central domed sump cap** + curved dark metallic feedlines (NO orange!).
  3. `5x` (`MountPlate_5x`, `eng5a..e`, `size 2`, center + `4` @ `r = 1.620 m` cardinal): heavy cruciform brushed-titanium blast-divider baffles + reinforced center bay + 5 deep beveled circular titanium cups (`OD <= 1.62 m`, fits `5× Mastodon`/`Porpoise`/`Vector`/`Walrus`).
  4. `7x` (`MountPlate_7x`, `eng7a..g`, `size 2`, center + `6` @ `r = 1.620 m` hex): New Glenn `NR-L3` style — 6 radial brushed-titanium blast webs + 7 deep beveled circular titanium cups (`chord = 1.62 m`, fits `7× 1.875 m` or `7× Vector`/`Walrus`).
  5. `9x` (`MountPlate_9x`, `eng9a..i`, `size 1`, center + `8` @ `r = 1.780 m` octant, matching `EP-50` `N9=1.778`): true Falcon 9 Octaweb — 8 deep (`80–100 mm`) radial gunmetal/titanium blast-divider baffles linking reinforced center bay to heavy waffle-ribbed inner skirt, matte black carbon-fibre tiled TPS floor, 9 deep stepped bolted circular titanium gimbal cups (`chord = 1.362 m`, rim `1.30 m`, clears `9× Vector 1.214` AND `9× Walrus 1.26`).

## Deterministic Verification & Deliverables (All Mandatory)
1. **Pure-Python tests (`alr50/test_kinematics.py`):**
   - Full `0%..100%` deploy sweep for `5.55 m @ 45°` legs (`0` leg/actuator/skirt/upper-tank collisions, `>= 2 mm` clearances, `DropBulkhead >= 3.65 m`, `0°` footpad leveling, positive actuator nesting).
   - Verify all 5 mount cluster clearances (`4x` Mainsail `1.84`, `5x`/`7x` `1.62`, `9x` Walrus `1.26` / Vector `1.214`) and `13x` removed.
   - Add an explicit `.mu` downward-normal audit verifying `AftBulkhead` and all 5 `MountPlate_*` bottom surfaces face strictly downward (`Unity -Y`).
   - Run `.venv/bin/python mods/OOPS_Parts/alr_v2/alr50/test_kinematics.py` -> PASS.
2. **Cycles Bake & `.mu` Export:**
   - Re-bake all 4 `2048x2048` `_DIFF.png` (`_SpecColor = 0.7529`, `_Shininess = 0.30`) and OpenGL `+Y` `alr50_NRM.png` (`t_bump.type = True`).
   - Stage `oops-alr-500.mu`, `oops-alr-500.cfg`, and all 5 PNGs in `mods/OOPS_Parts/alr_v2/export/GameData/OOPS_Parts/Parts/ALR/`.
   - Run `.venv/bin/python tools/mu_parser.py --mu mods/OOPS_Parts/alr_v2/export/GameData/OOPS_Parts/Parts/ALR/oops-alr-500.mu` -> `0` errors.
3. **Round-Trip Visual QA Sheets & GIF (rendered from the RE-IMPORTED `.mu` + baked PNGs in Blender Cycles CPU):**
   - `mods/OOPS_Parts/alr_v2/alr50/out/mounts_roundtrip_grid.png`: Left = large 3/4 underside hero of `9x` Octaweb showing deep 3D blast dividers, waffle inner skirt, matte-black carbon-fibre tiled TPS floor, 9 brushed-titanium gimbal cups; Right = 2x2 crisp bottom orthos of `1x`, `4x` (zero orange!), `5x`, `7x`.
   - `mods/OOPS_Parts/alr_v2/alr50/out/parity_roundtrip_sheet.png`: Side-by-side re-imported `oops-alr-500.mu` mounted under a live ReStock `5 m` fuel tank + beside live `EP-50`, showing both STOWED (`+1.02 m` clean conformal tuck onto upper `5 m` tank) and DEPLOYED (`45°` stance with a `3.34 m` engine-height clearance bar cleanly clearing the ground plane).
   - `mods/OOPS_Parts/alr_v2/alr50/out/alr50_longleg_deploy.gif`: Animated stowed->deployed ping-pong GIF (via `/usr/bin/ffmpeg` 2-pass palette, `:expansion=none`) of the lengthened `5.55 m @ 45°` legs under a `5 m` tank cylinder.

Run each Blender build/bake/render once per meaningful change. When done, summarize exact metrics (`test_kinematics`, `mu_parser`, downward-normal verification, ground drop/stance, exported file sizes, and render paths).
