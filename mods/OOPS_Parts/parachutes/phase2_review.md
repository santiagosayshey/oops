# OOPS Aerospace — `PRS` Parachute Recovery System
## Phase 2 — PBR Look-Dev, Radial Geometry Cleanups & Skinned Canopy Rig Review Gate

Open in VS Code Markdown preview (`Ctrl+Shift+V`) to inspect all 3 Cycles PBR (`OPENIMAGEDENOISE` + `AgX`) look-dev sheets verifying the 3 radial geometry cleanups, `3` Deferred-calibrated housing finishes, `4` flush coplanar `StatusLED` states, `3` skinned single-canopy shapes, and `4` custom `B9PartSwitch` canopy texture patterns.

---

## 1. Mandatory Radial Cleanups & Automated UV / Kinematics / Rig Audit

1. **Radial Cleanups Verified Across All 5 Cartridge Specs:**
   - **Removed square backplate:** Faceted cartridge now mounts 100% flush at `Y = 0` along its chamfered footprint (zero protruding base slab).
   - **Flush coplanar `StatusLED`:** Recessed sapphire window disc seated flush (`<= 0.35 mm` hairline seam) into both `PRS-RM1`'s dark-titanium nose bevel and `PRS-MI12`'s outer rim (zero raised bezel/box protrusion).
   - **Removed 4 side fastener ears / set screws:** Uninterrupted sleek `45°`-chamfered cartridge flanks.
2. **Kinematics (`test_kinematics.py`):** `7/7` tests PASS (`0` collisions across all `8` parametric specs, `0°..110°`).
3. **UV / Mesh / Bone-Rig Bake Readiness (`out/phase2_audit.json`):**
   - `0` missing UV layers, `0` NaN UVs, `0` degenerate zero-area faces across all hero housing, bay, bag, door, LED, and canopy meshes.
   - `11`-bone procedural `CanopyArmature` (`B_RiserBase -> B_RiserMid -> B_Swivel -> B_CanopySkirt -> B_CanopyRing_2 -> B_CanopyRing_1 -> B_CanopyApex` + `B_Lobe_{N,E,S,W}`) verified bound with smooth skinning weights for Phase 3 `ModuleOOPSParachuteHousing` + `OOPSCanopyCollapseGhost` (wind rustling/breathing, multi-canopy repulsion, low-speed gravity droop, and ground-drape collapse).
4. **KSP `Deferred` Smoothness Calibration (Diffuse Alpha Bake Targets):**
   - `ReStock White`: `50–70` (`Roughness 0.54–0.66`, warm semi-matte composite)
   - `Dark Thermal`: `25–42` (`Roughness 0.76–0.86`, matte sintered ceramic TPS)
   - `Bare Machined Metal`: `110–140` (`Roughness 0.32–0.44`, directional brushed `7075-T6` aluminum)
   - Anodized `Ti-6Al-4V` trim: `55–85` with tight `ShaderNodeBevel` silver chamfer burnishing (`145–160`), mirror `316` stainless exit fairlead (`210`), quilted ripstop nylon bag (`22–32`), ripstop canopy weave (`45–65`). Zero orange rust.

---

## 2. `PRS-RM1 'Levante'` — 3 Radial Cleanups & 3 Housing Finishes

![PRS-RM1 Radial Cleanups and 3 Deferred-Calibrated Housing Finishes](renders/p2_01_hero_cleanups_and_finishes.png)

---

## 3. `PRS-MI12 'Alize'` Below Live `dockingPort2` & 4 Flush Coplanar LED States

![PRS-MI12 PBR Stack-Up and 4 Flush Coplanar StatusLED Macros](renders/p2_02_mi12_finishes_and_leds.png)

---

## 4. Three Skinned Single-Canopy Shapes & Four Custom `B9PartSwitch` Patterns

![PRS 3 Skinned Single-Canopy Shapes and 4 Custom B9PartSwitch Canopy Patterns](renders/p2_03_canopies_and_patterns.png)

---

## 5. Phase 2 Gate Sign-Off

- **Hero PBR `.blend` scenes:** `mods/OOPS_Parts/parachutes/out/{prs_rm1_phase2.blend,prs_mi12_phase2.blend}`
- **Next step upon approval:** **Phase 3 — UV Bake, `OOPS_Parts.dll` (`ModuleOOPSParachuteHousing` + `ModuleOOPSDragParachute` + `OOPSCanopyCollapseGhost`) & Hero `.mu` Prototypes** (`PRS-RM1` + `PRS-MI12` exported via `io_object_mu`, verified in `tools/mu_parser.py` `0` errors, Craft Studio `/studio`, and live KSP drop/runway/repack/LED test).
