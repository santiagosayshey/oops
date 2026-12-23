# OOPS Aerospace — `AF-50 'Peregrine'` (`5.0 m`) Aero Flaps
## Phase 2 Cycles PBR Look-Dev, Polish & `RHF-50` Parity Review Gate

Open in VS Code Markdown preview (`Ctrl+Shift+V`) to review all 5 `RHF`-matched Cycles PBR finishes, high-res shroud/seal/knuckle engineering macros, and direct stacked parity directly below the real shipped `oops-rhf-500.mu` (`RHF-50 'Deinosuchus'`).

**Phase 1 Rev 2 Operator Polish Applied (Silhouette & Pure Rotary Hinge Locked):**
- **(a) Zero Aft/Fore Slot Shadow Crease:** Re-sculpted the fore ogive dome and slender aft teardrop tail cone into pure `C1`/`C2` glass-smooth aerodynamic domes meeting the recessed rotary bay at chamfered satin-titanium bulkheads — eliminating the pinched shadow notch above/below the hinge slot and removing dorsal specular banding while increasing `AF-50` dorsal dome clearances (`92.7 mm` Fwd / `77.8 mm` Aft across `0°..95°`, `0` collisions).
- **(b) Braided Labyrinth Seal & Recessed `Ti-6Al-4V` Knuckle Readability:** Opened the dorsal arc of the blade root barrel (`90°..166°` inside the knuckle bay, keeping the windward `166°..270°` RCC plasma shield 100% continuous), upgraded the `6+7` interlocking CNC `Ti-6Al-4V` rotary knuckles with machined relief grooves, bolted dorsal blade straps, dark `MoS2` thrust washers & continuous shaft, and sculpted a `24 mm` diagonal chevron-braided graphite/Inconel labyrinth rope seal seated behind a clean monolithic dark-graphite RCC cheek lip.
- **(c) Generous Macro Margins & Bake-Ready UVs:** Added clean top/bottom framing margins around the fore dome and aft tail tip, and populated animation-locked `PhysUV` (`1.0 UV = 1.0 m`), `PanelUV`, and unit-box bake-ready `UVMap` across all 8 flap meshes (`19,724` polys, `0` missing UVs, `0` NaN UVs, `0` degenerate faces).

---

## 1. All 5 `RHF`-Matched `B9PartSwitch` Finishes (Windward `85°` + Dorsal `45°`)

| Finish | Windward (`-Y`) & Cheek | Dorsal (`+Y`) & Teardrop Dome | Hardware & Normal Set (Phase 3) |
|---|---|---|---|
| **`StarshipTPS`** *(default)* | `24 cm` beveled matte-charcoal hex TPS + monolithic dark RCC rim/cheek | Stacked brushed `304L` satin stainless panels + staggered hex border & graphite retainer | Warm satin CNC `Ti-6Al-4V` (`hw_flight`) + `half_tps_NRM` |
| **`ReStockWhite`** | `24 cm` beveled matte-charcoal hex TPS + dark RCC rim/cheek | Warm satin off-white ReStock panels + charcoal asymmetric double pinstripe + dark hatches | Cool satin CNC `Ti-6Al-4V` (`hw_flight`) + `half_tps_NRM` |
| **`ReStockClean`** | Clean warm off-white ReStock panels + double pinstripe + dark RCC rim (`0` hex) | Clean warm off-white ReStock panels + double pinstripe + dark hatches (`0` hex) | Cool satin CNC `Ti-6Al-4V` (`hw_flight`) + `bare_metal_NRM` |
| **`DarkThermal`** | Full `24 cm` beveled matte-charcoal hex TPS + dark RCC rim | Full `24 cm` beveled matte-charcoal hex TPS across dorsal blade & dome | Hard-anodized blackened `Ti-6Al-4V` (`hw_dark`) + `full_tps_NRM` |
| **`BareStainless`** | Full brushed `304L` satin stainless panels + stainless edge cap (`0` RCC / `0` hex) | Full brushed `304L` satin stainless panels + flush rivets & hatches (`0` hex) | Raw brushed satin `Ti-6Al-4V` (`hw_flight`) + `bare_metal_NRM` |

![AF-50 Peregrine Five RHF-Matched Cycles PBR Finishes Matrix](renders/p2_01_five_finishes.png)

---

## 2. High-Res Teardrop Shroud, Chevron-Braided Seal & Recessed `Ti-6Al-4V` Knuckle Macros

![AF-50 Peregrine Phase 2 Shroud, Braided Seal and Rotary Hinge Macros](renders/p2_02_hinge_shroud_pbr_macro.png)

---

## 3. `5.0 m` SSTO Stack Parity Directly Below Shipped `RHF-50 'Deinosuchus'` (`oops-rhf-500.mu`)

Imported the actual shipped `GameData/OOPS_Parts/Parts/rhf/oops-rhf-500.mu` wired strictly with its colocated baked `rhf50_*_DIFF.png` and `rhf50_*_NRM.png` maps directly above `AF-50F` Forward (`0.67 m` clearance below `RHF-50` base collar) and `AF-50A` Aft on a `32 m` `5.0 m` SSTO stack. *(Note: the slight metallic reflection contrast delta between procedural Cycles `304L` below and KSP-baked `RHF-50` above converges 1:1 during Phase 3 `KSP/Bumped Specular` Diffuse+Alpha smoothness baking.)*

![AF-50 Peregrine Stacked Below Real Shipped RHF-50 Deinosuchus](renders/p2_03_rhf50_ssto_parity.png)

---

## 4. Phase 2 Gate Sign-Off

- **Hero PBR Blender Scene:** `mods/OOPS_Parts/flaps/out/af50_phase2.blend` (`8` meshes, `19,724` polys, `UV/Bake audit: OK`)
- **Kinematics Verification:** `.venv/bin/python mods/OOPS_Parts/flaps/test_kinematics.py` (`0` collisions across all `6` specs & chiral L/R pairs, `0°..95°`)
- **Next step upon approval:** **Phase 3 — `2048×2048` Cycles Bake, `AF-50 'Peregrine'` (`4` Chiral `.mu` + `.cfg`) Prototype & Live KSP Belly-Flop Flight Test** (`io_object_mu` export, `tools/mu_parser.py` `0` errors, Craft Studio verify, and live KSP VAB/pad/atmospheric `ModuleAeroSurface` verification).
