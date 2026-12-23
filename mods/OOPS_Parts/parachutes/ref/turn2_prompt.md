# Claude Opus 5.6 — Phase 2 Brief: Polish, Real Per-Part Bake, 4-Part `.mu`/`.cfg` Export, Plugin Fixes & Round-Trip Parity

Phase 1 passed independent Photo Analyst review and `test_kinematics.py` (11/11 PASS, `0` coplanar overlaps, `0` open edges, `0` penetrations). Great work on the sleek curved ReStock silhouette, ceramic white/blue match, and jewel-like sapphire LEDs!

Now execute **Phase 2** cleanly inside the SAME scope (**ONLY** edit inside `/home/schau/code/ksp/mods/OOPS_Parts/parachutes/` excluding `preview/` and `/home/schau/code/ksp/mods/OOPS_Parts/plugin/` — **NEVER** touch `/mnt/c/.../GameData/`, `persistent.sfs`, `.craft`, or `RealChute`).

---

## 1. Apply 5 Surgical Visual Polish Fixes (from Independent Photo Analyst Audit)
1. **Verify Left Clamshell Door on `PRS-R1` Open Bay:** In `reboot_parity_sheet.png`'s open-bay macro, the right clamshell door was crisp but the left clamshell door was not visible. Check whether it was hidden/rotated the wrong direction in the render script OR clipped; lock the exact Blender AND Unity `leftSign`/`rightSign` so **BOTH** doors swing cleanly OUTWARD (`0° -> 105°`) away from the hull on both radials (`-Y` Blender / `-Z` Unity) and inlines (`+Y` Blender / `+Z` Unity), and verify BOTH open doors are clearly visible in the round-trip render!
2. **Invert Stencils on `DarkThermal`:** Make the lower `PRS-R1`/`PRS-R2` ID and `STATUS` stencils light gray/off-white on `DarkThermal` (matching the legible inner door text) so nothing reads dark-on-dark.
3. **Deepen & Sharpen `BareMetal`:** Darken the base albedo slightly (`sRGB ~142–162`) and boost directional brushed-aluminum grain & Smoothness (`145–175/255`) so `BareMetal` reads unmistakably metallic and clearly distinct from `ReStockWhite`.
4. **Lighten Inline Open-Bay Interior & Tighten LED Nose Seam:** Brighten the recessed inline bay liner walls slightly (satin gunmetal `RGB ~85–102` with clear structural ribs & `REPACK PARACHUTE HERE` stencil) so the open `PRS-I12` bay reads with machined depth instead of near-black, and thin/sharpen the soft curved nose panel seam above the radial LED bezel.
5. **Protect Stencils from Wear Scuffs:** Mask paint-edge wear scuffs clear of `MONSOON` / `LEVANTE` / `PRS-*` stencil text so lettering stays razor crisp.

---

## 2. Rewrite `export_prs_mu.py` — True Per-Part Cycles Bake & Consolidated 4-Part `.mu`/`.cfg` Export
Stage everything into `/home/schau/code/ksp/mods/OOPS_Parts/parachutes/export/GameData/OOPS_Parts/` (remove any stale old 8-part `.mu`/`.cfg` files from `export/GameData/OOPS_Parts/Parts/parachutes/` first so only the clean 4-part family remains!).

### 2.1 Real Per-Part Cycles Baked Textures (ZERO 9-Swatch-Cube Hack!)
- Bake **REAL** Cycles `2048×2048` `_DIFF.png` (sRGB albedo + calibrated Deferred Smoothness in Alpha!) and crisp OpenGL `+Y` `_NRM.png` (strong panel/rivet/bevel relief, `t_bump.type = True`) directly onto the continuous non-overlapping per-part bake UVs!
  - Share atlases smartly so colocated file count stays lean (e.g., `oops_prs_radial_{white,dark,metal}_DIFF.png` + `oops_prs_radial_NRM.png` shared by `PRS-R1`/`PRS-R2` OR per-part if stencils include part codes; `oops_prs_inline_{white,dark,metal}_DIFF.png` + `oops_prs_inline_NRM.png`; plus orthogonal `oops_prs_role_{main_blue,drogue_orange,drag_yellow}_DIFF.png` + `oops_prs_role_NRM.png` for `PRS_RoleTrimMat`!).
  - Match live ReStock shader properties: `KSP/Bumped Specular` with `_SpecColor = (0.7529, 0.7529, 0.7529, 1.0)`, `_Shininess = 0.30` on housings/role-trim, `_Shininess = 0.315` on canopies!
  - Preserve our 4 approved `2048×2048` canopy textures (`oops_prs_canopy_{orange,apollo,duna,checker}_DIFF.png` + `oops_prs_canopy_NRM.png`) and `64×64` sapphire LED textures (`oops_prs_led_DIFF.png` + `oops_prs_led_EMISSIVE.png`).
  - **CRITICAL ANTI-SHIMMER RULE:** NEVER disconnect vertices per face when exporting meshes! Preserve smooth welded vertices across curved shells and apply `EDGE_SPLIT` only on intentional hard creases, so KSP MikkTSpace tangents are 100% continuous with zero Deferred specular shimmer.

### 2.2 Exact `.mu` Hierarchy & Multi-Role Skinned Canopies (`4` Parts)
Export `oops-prs-inline-0625`, `oops-prs-inline-125`, `oops-prs-radial-1`, `oops-prs-radial-2`:
- `HousingRoot`: `HousingBody`, `RiserBayInterior`, `PackedCanopyBag` (`capName`), `HatchPivot_L`/`HatchCover_L`, `HatchPivot_R`/`HatchCover_R`, and `RiserStrop` (tagged `Icon_Hidden`, toggled visible ONLY during `SEMIDEPLOYED`/`DEPLOYED` by `ModuleOOPSParachuteHousing`!).
- `StatusLED`: direct child of part root (strictly outside `HousingRoot` and `CanopyRoot`, `KSP/Emissive/Specular`), oriented so Unity local `+Z` points OUTWARD away from the housing on BOTH radial and inline (verified in `.mu`!).
- `CanopyRoot` (`canopyName`, tagged `Icon_Hidden`, Unity `forward (+Z)` == part `+Y` UP!):
  - On radials: placed at `radial_canopy_root(spec)` right outside the open `-Y` bay mouth.
  - On inlines: placed directly at the **open bay mouth stainless fairlead** `(0, fairlead_y, fairlead_z)` so the riser ALWAYS emerges straight out of the actual open bay mouth regardless of `ModuleParachute` roll!
  - Child `RiserRig` -> `CanopyArmature` (`B_RiserBase` .. `B_Lobe_W`, all tagged `Icon_Hidden`) + role-specific skinned meshes (ALL tagged `Icon_Hidden`, sharing `CanopyArmature` at the unified skirt plane per `ref/ground_truth.md`!):
    - Radials: `Canopy_Main` + `RiserLines_Main` (Disk-Gap-Band), `Canopy_Drogue` + `RiserLines_Drogue` (Conical Ribbon), `Canopy_Drag` + `RiserLines_Drag` (Cruciform — `12.5 m` / `R=2.4 m` on `PRS-R1`, **`16.0 m` / `R=3.6 m` (`7.2 m` span) on `PRS-R2`** so it streams well behind `Helios 2`'s tail fins!).
    - Inlines: `Canopy_Main` + `RiserLines_Main` (Disk-Gap-Band), `Canopy_Drogue` + `RiserLines_Drogue` (Conical Ribbon).
- Root `ET_ANIMATION`: `semiDeploy` + `fullyDeploy` clips (`0.000 s .. 0.833 s`).
- Rigid convex `COLLIDER_Housing*` on base housing only (zero colliders on hatch covers or canopies; hollow ring of boxes around `0.66 m` FreeIva bore on `PRS-I12`).

### 2.3 Consolidated `.cfg`s with 3 Orthogonal `ModuleB9PartSwitch` Switchers (All `affectDragCubes = false`)
1. `parachuteRole` (`Role`): `Main` (Blue) / `Drogue` (Orange) / `Drag` (Yellow-Black on radials only).
   - Switches: `transform = Canopy_*` + `transform = RiserLines_*`, `TEXTURE` on `PRS_RoleTrimMat` (`currentTexture = oops_prs_role_main_blue_DIFF`), `addedMass`, `addedCost`, `primaryColor`/`secondaryColor`, `descriptionSummary`/`descriptionDetail`, AND `MODULE { IDENTIFIER { name = ModuleOOPSParachute } DATA { ... } }` setting immutable role fields (`roleId`, `groundOnly`, `clampMinAirPressure`, `defaultMinAirPressure`, `defaultDeployAltitude`, `autoCutSpeed`, `semiDeploymentSpeed`, `deploymentSpeed`, `chuteMaxTemp`, `machHeatMultBase`, `semiDragArea`, `semiDragCd`, `fullDragArea`, `fullDragCd`, `roleRiserLength`, `roleCanopyRadius`) matching the exact performance table in `ref/ground_truth.md`!
   - **CRITICAL:** Do NOT put `minAirPressureToOpen` or `deployAltitude` inside B9 `DATA {}` — let `ModuleOOPSParachute` apply `defaultMinAirPressure`/`defaultDeployAltitude` ONLY when `appliedRoleId != roleId` so user VAB tweaks & saved flight `persistentState` are NEVER clobbered on flight reload!
2. `housingFinish` (`Housing Finish`): `ReStockWhite` / `DarkThermal` / `BareMetal` (swaps `PRS_HousingMat` `_MainTex` via exact `currentTexture` match!).
3. `canopyPattern` (`Canopy Pattern`): `ReStockOrange` / `ApolloRingsail` / `DunaBinary` / `FlightTestChecker` (swaps `PRS_CanopyMat` `_MainTex` on `CanopyRoot`).
4. Update colocated `FreeIva_PRS.cfg` (`@PART[oops-prs-inline-125]`) and `OOPS_PRS_VABOrganizer.cfg` (`@PART[oops-prs-*]:FINAL`).

---

## 3. Fix & Consolidate `OOPS_Parts.dll` (`/home/schau/code/ksp/mods/OOPS_Parts/plugin/`)
Check `OOPS_Parts.csproj` first, then implement & compile (`0` warnings / `0` errors) via `mods/OOPS_Parts/plugin/build.sh` (NO `--deploy` flag!) and stage the resulting DLL into `mods/OOPS_Parts/parachutes/export/GameData/OOPS_Parts/Plugins/OOPS_Parts.dll`:

1. **Replace `ModuleOOPSDragParachute.cs` with unified `ModuleOOPSParachute.cs : ModuleParachute`:**
   - Exposes `[KSPField]`: `roleId`, `appliedRoleId` (`isPersistant = true`), `groundOnly`, `defaultMinAirPressure`, `defaultDeployAltitude`, `semiDragArea`, `semiDragCd`, `fullDragArea`, `fullDragCd`, `roleRiserLength`, `roleCanopyRadius`.
   - `PassedAdditionalDeploymentChecks() => !groundOnly || (vessel != null && vessel.LandedOrSplashed);`
   - `[KSPEvent(guiActive = false, guiActiveEditor = false)] public void ModuleDataChanged(BaseEventDetails data)` + `OnStart(StartState state)`:
     - Updates `SEMIDEPLOYED` & `DEPLOYED` `DragCube`s in-place (`Area[0..5]`, `Drag[0..5]`, `Depth[0..5]`), calls `part.DragCubes.ForceUpdate(true, true, false)` and `CalcBaseStats()`.
     - Updates `Fields["minAirPressureToOpen"].uiControlEditor` & `uiControlFlight` `minValue = clampMinAirPressure` and clamps `minAirPressureToOpen`.
     - When `appliedRoleId != roleId`: applies `defaultMinAirPressure` & `defaultDeployAltitude` and updates `appliedRoleId = roleId`.
     - Syncs `ModuleOOPSParachuteHousing` (`isDragChute`, `nominalRiserLength`, `nominalCanopyRadius`).
2. **Fix `ModuleOOPSParachuteHousing.cs`:**
   - Add `riserStropName = "RiserStrop"` toggle: visible ONLY in `SEMIDEPLOYED`/`DEPLOYED`, hidden in Editor/`STOWED`/`ACTIVE`/`CUT`.
   - Verify exact `leftSign`/`rightSign` door pivot signs match the `-Z` outward radial & `+Z` outward inline `.mu`s cleanly (`0° -> 105°` swinging OUTWARD!).
   - **Deployment Gate before Collapse Ghost:** Record `_semiDeployStartTime` when entering `SEMIDEPLOYED` and cache `_bRiserBase`. Only spawn `OOPSCanopyCollapseGhost` on `SEMIDEPLOYED/DEPLOYED -> CUT` if `_inflation >= 0.25f && (Time.time - _semiDeployStartTime) >= 0.35f` and (`_bRiserBase == null || _bRiserBase.localScale.z >= 0.35f`).
   - Add `SyncFromParachuteRole(bool dragChute, float riserLen, float canopyRadius)`.
3. **Fix `OOPSCanopyCollapseGhost.cs` (Fixes ALL Live Flight Hang/Vertical Bugs from `20261223200608_1.jpg` & `20261223201831_1.jpg`!):**
   - **B9 Active-Only Renderers:** Use `GetComponentsInChildren<Renderer>(includeInactive: false)` so disabled B9 role canopies (`Canopy_Drogue`/`Canopy_Drag`) are NEVER turned on in the collapse ghost!
   - **Horizontal Ground Lie-Down (NEVER `_upAxis`!):** Compute `horizDir = Vector3.ProjectOnPlane(cutAxisWorld, _upAxis)`; if near-vertical, fall back to `Vector3.ProjectOnPlane(outwardWorld, _upAxis)` (or `Vector3.Cross(_upAxis, Vector3.right)`). Rotate `_flatRot = Quaternion.AngleAxis(twistDeg, _upAxis) * Quaternion.FromToRotation(axisNorm, horizDir) * _startRot` so EVERY cut canopy (capsule main AND runway drag) flops over HORIZONTALLY onto the ground/runway!
   - **True Inward Deflation & Ground Drape:** Collapse `B_CanopySkirt` / `B_CanopyRing_2/1` / `B_CanopyApex` **RADIALLY INWARD** (`1.0 -> 0.28..0.38` deflated cloth heap, NEVER `1.08`!), AND collapse/fold `B_RiserMid`, `B_Swivel`, AND `B_CanopySkirt` positions down so the canopy physically falls onto the ground/tarmac!
   - **Canopy-Center Ground Raycast + Hard Guaranteed Destruction:** Raycast ground height at the actual canopy center (`transform.position + currentAxis * canopyDist`) across `(1 << 15) | (1 << 28) | (1 << 19)` + celestial body terrain altitude fallback. Use crisp timing (`restDuration = 3.5f`, `fadeDuration = 1.5f`), fade via `_Opacity`/`_Color.a` PLUS smooth scale shrink so it ALWAYS vanishes cleanly under `Deferred`, and enforce a **HARD UNCONDITIONAL MAX LIFETIME CAP (`9.0f` seconds -> `Destroy(gameObject)`)**!

---

## 4. Round-Trip `.mu` Verification & Cycles Round-Trip Parity Render
*(Run each build/export/render script once per meaningful change — no recursive loops.)*
1. Run `test_kinematics.py` (confirm `100%` PASS after polish), `export_prs_mu.py` (export all 4 `.mu` + `.cfg` + baked PNGs, confirm `tools/mu_parser.py` `0` errors + exact attach/exit/tag/clip/B9 invariants), `plugin/build.sh` (`0` warnings / `0` errors), and `.venv/bin/python tools/lint.py` (`0/0`).
2. Render `/home/schau/code/ksp/mods/OOPS_Parts/parachutes/out/reboot_roundtrip_sheet.png`: re-import the **ACTUAL exported `.mu` binaries** (`oops-prs-radial-1.mu`, `oops-prs-radial-2.mu`, `oops-prs-inline-125.mu`, `oops-prs-inline-0625.mu`) via `io_object_mu.import_mu(..., False, False)`, shaded STRICTLY with their **ACTUAL baked colocated PNG textures** (`_DIFF`, `_NRM`, `_EMISSIVE`, role trim PNGs) right next to real imported `restock-parachute-radial-1.mu` & `restock-fueltank-125-2.mu`, showing:
   - `PRS-R1` beside `Mk2-R` on ReStock 1.25m tank (closed + open with BOTH doors clearly visible!),
   - `PRS-R1` Role trims (Blue/Orange/Yellow-Black) + `DarkThermal` (legible inverted stencils!) + `BareMetal` (distinct brushed metal!),
   - `PRS-I12` stacked on ReStock 1.25m tank (closed + open bay with visible lightened bay interior + riser emerging out of bay mouth),
   - `PRS-R2` Drag cruciform canopy scale check (`16 m` riser, `7.2 m` span!).
3. Inspect `reboot_roundtrip_sheet.png` yourself via `Read` (native vision) and fix any obvious visual/export issue before finishing.

Keep your final summary concise (`<= 25` lines): list staged files, `mu_parser`/kinematics/`build.sh`/`lint.py` results, and honest visual verification of `reboot_roundtrip_sheet.png`.
