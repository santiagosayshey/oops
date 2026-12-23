# Claude Opus 5.6 — Phase 3 Final Polish: Operator Radial Revisions + Final Bake & Round-Trip Verification

Phase 2 is awesome — `PRS-I12` inline, `PRS-R2` drag canopy scale, `BareMetal`, all 3 role trims, and the C# plugin fixes passed audit cleanly!
The operator peeked early at the radial renders and requested **3 targeted visual revisions** on the radial housings (`PRS-R1` & `PRS-R2`), plus 2 tiny polish items from our round-trip Photo Analyst audit.

**STRICT SCOPE:** Edit ONLY inside `/home/schau/code/ksp/mods/OOPS_Parts/parachutes/` (NEVER touch `preview/`) and `/home/schau/code/ksp/mods/OOPS_Parts/plugin/`. NEVER touch `/mnt/c/.../GameData/`, `persistent.sfs`, `.craft`, or `RealChute`.

---

## 1. Apply the 3 Operator Radial Revisions (`PRS-R1` & `PRS-R2`)
1. **Curved Rectangle Silhouette (NOT Egg-Like / Ovoid):**
   - Replace the asymmetric egg/ovoid planform taper (`crown_z0_m` nose narrowing) with a **sleek curved rectangle**: **parallel side flanks** with **smooth, generously rounded corners** and **soft curved/crowned aerodynamic shoulders** (symmetric or very subtly refined top-to-bottom — neither egg-shaped nor a sharp brick!).
   - Keep the slim low-profile thickness (`~80 mm` on `PRS-R1`, `~108 mm` on `PRS-R2`), exact `-Y` outward axis (matching `restock-parachute-radial-1.mu`), conformal `+Y` hull tuck, flush twin curved clamshell doors opening cleanly to `105°`, and `>= 2.0 mm` clearance / `0` coplanar overlaps.
2. **Declutter Upper Front Face (Clean ReStock Restraint):**
   - Dial back the visual noise on the upper front face above the bay doors: remove the busy curved panel arc, `STATUS` text label, twin corner rivets, and twin lower recess notches so the upper nose reads clean, calm, and purposeful like live ReStock — just the sleek flush sapphire micro-LED with a compact, understated chamfered bezel seated cleanly on the curved ceramic shell.
3. **Backplate / Mounting Flange Matches Active Housing Finish (NOT Fixed Dark Metal):**
   - Map the radial mounting flange / perimeter base / backplate to the **active housing finish color** (`ReStock White` ceramic off-white on `ReStockWhite`, `Dark Thermal` charcoal on `DarkThermal`, and `Bare Metal` brushed aluminum ONLY on `BareMetal`) instead of fixed dark charcoal/gunmetal — eliminating the dark halo around the white radial housing on a white ReStock tank! Keep subtle crisp recessed bolt-hole dimples and soft crevice AO so it stays richly detailed and grounded.

## 2. Two Tiny Final Polish Fixes (from Round-Trip Audit)
4. **Legible Lower Chin ID Stencil on `DarkThermal`:** Ensure the `PRS-R1` / `PRS-R2` lower chin stencil is cleanly inverted to crisp light gray/off-white on `DarkThermal` (was still dark-on-dark in the round-trip sheet).
5. **Untwist `PRS-I12` / `PRS-I06` `RiserStrop` at Fairlead Roller:** Fix the mild twist in the short `RiserStrop` strap between the inline bay anchor hub and underside of the fairlead roller so the braided webbing lays flat over the roller cleanly.

---

## 3. Re-Verify, Re-Bake, Re-Export & Re-Render Round-Trip Sheet (Once — No Loops)
1. Run `.venv/bin/python mods/OOPS_Parts/parachutes/test_kinematics.py` -> confirm `100%` PASS (`0` open edges, `0` coplanar overlaps, `0` penetrations, `>= 2.0 mm` gap, `-Y` outward radial orientation, verified Unity door signs).
2. Re-run `export_prs_mu.py` in Blender `4.2.9` to re-bake the updated radial textures (and re-export all 4 `.mu` + `.cfg` cleanly into `mods/OOPS_Parts/parachutes/export/GameData/OOPS_Parts/Parts/parachutes/`, verifying `tools/mu_parser.py` `0` errors on all 4 `.mu` files — you can reuse the unchanged inline baked PNGs if inline housing UVs didn't change!).
3. Re-render `/home/schau/code/ksp/mods/OOPS_Parts/parachutes/out/reboot_roundtrip_sheet.png` from the **ACTUAL newly exported `.mu` binaries + baked PNGs** right next to real imported `restock-parachute-radial-1.mu` & `restock-fueltank-125-2.mu`, showing clearly:
   - The new **curved rectangle** `PRS-R1` silhouette + **finish-matched backplate** + **clean decluttered upper front face** right next to real `Mk2-R` on the real ReStock 1.25m tank (closed + open both doors),
   - All 3 Role trims (`Main` Blue / `Drogue` Orange / `Drag` Yellow-Black) and all 3 Housing Finishes (`ReStock White` with white backplate, `Dark Thermal` with dark backplate & crisp light chin stencil, `Bare Metal` with brushed metal backplate),
   - `PRS-I12` open bay with untwisted strop over the roller + `PRS-R2` Drag canopy scale check.
4. Inspect `reboot_roundtrip_sheet.png` yourself via `Read` (native vision) to confirm all 3 operator revisions + 2 polish items look spot-on, and confirm `.venv/bin/python tools/lint.py` passes `0/0`.

Keep your final summary concise (`<= 20` lines): confirm all 3 operator revisions, `test_kinematics.py` / `mu_parser` / `lint.py` results, and honest visual verification of `reboot_roundtrip_sheet.png`.
