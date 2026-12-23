# Claude Opus 5.6 — Phase 1 Brief: ReStock-Calibrated Parachute Geometry, Kinematics & Look-Dev Parity

You are rebooting the OOPS Aerospace `PRS` Parachute Family for KSP `1.12.5` + `Deferred` to genuine **ReStock visual parity** and **zero flight bugs**.
This is **Phase 1 of a 2-phase session** (Geometry, Kinematics, ReStock-Calibrated Look-Dev, and Side-by-Side Cycles Parity Renders). Phase 2 (via `--resume`) will handle real per-part UV baking, consolidated 4-part `.mu`/`.cfg` export, and the C# `OOPS_Parts.dll` fixes.

## Strict Ownership & Safety Boundaries
- Edit ONLY inside `/home/schau/code/ksp/mods/OOPS_Parts/parachutes/` (**NEVER** touch `preview/`) and `/home/schau/code/ksp/mods/OOPS_Parts/plugin/`.
- **NEVER** touch live `/mnt/c/.../GameData/`, `persistent.sfs`, `.craft` files, or `RealChute`.

## 1. Read Ground Truth & Live ReStock References First
1. Read `/home/schau/code/ksp/mods/OOPS_Parts/parachutes/ref/ground_truth.md` (authoritative measurements, ReStock shader/albedo/smoothness calibration, verified radial `-Y` outward axis, inline bay-mouth `CanopyRoot` fix, 4-part `B9PartSwitch` consolidation, and bug root causes).
2. Read `/home/schau/code/ksp/mods/OOPS_Parts/parachutes/reboot_brief.md` and `/home/schau/code/ksp/.agents/skills/ksp-part-modding/SKILL.md`.
3. Visually inspect the converted live ReStock PNGs in `/home/schau/code/ksp/mods/OOPS_Parts/parachutes/ref/` using `Read` (native vision):
   - `restock-parachutes-1-rgb.png`
   - `restock-parachutes-1-smoothness.png`
   - `restock-parachutes-1-n-rgb.png`
   - `restock-fueltank-125-1-rgb.png`
   Study Nertea's visual craftsmanship closely: warm-neutral ceramic off-white with subtle painterly mottling, gunmetal bolted flanges, recessed access bays with radial ribs, crisp panel seams with light bevel highlights, micro-rivets, subtle neutral crevice AO, and desaturated Blue/Orange role accents.
4. Inspect `/home/schau/code/ksp/mods/OOPS_Parts/mk3_lander/render_phase2.py` (around `_import_restock_375_tank`) for the exact proven `io_object_mu.import_mu(..., False, False)` + ReStock texture wiring in Blender `4.2.9` (`/home/schau/.local/bin/blender`), plus existing `kinematics.py`, `test_kinematics.py`, `builder.py`, and `materials_pbr.py`.

## 2. Phase 1 Engineering & Visual Outcomes (4-Part Consolidated Family)
Redesign `kinematics.py`, `test_kinematics.py`, `builder.py`, and `materials_pbr.py` for the **4-part consolidated family** (`oops-prs-inline-0625`, `oops-prs-inline-125`, `oops-prs-radial-1`, `oops-prs-radial-2`):

1. **Radial Silhouette (`PRS-R1 'Levante'` Compact & `PRS-R2 'Monsoon'` Heavy):**
   - Replace the stark sharp-edged boxy chamfered slab with a **sleek, subtly curved, aerodynamic ReStock-grade conformal housing** — smooth organic crown/flank curvature and soft beveled fillets (slim and low-profile, `~0.24 × 0.44 × 0.080 m` on `PRS-R1`, `~0.34 × 0.62 × 0.108 m` on `PRS-R2`, **NOT** a bulky bulbous teardrop and **NOT** a sharp chamfered box!).
   - **MANDATORY AXIS SIGN (100% verified against live `restock-parachute-radial-1.mu`):** Orient **Blender `-Y` = OUTWARD** (`Y < 0`, exporting to Unity `-Z`: doors, curved shell crown, bay opening, sapphire LED face `-Y`!) and **Blender `+Y` = INWARD** (`Y >= 0`, subtle conformal hull tuck `+0.012..+0.022 m` matching `restock-parachute-radial-1.mu` with `node_attach = 0, 0, 0, 0, 0, -1`). Blender `+Z` = UP / NOSE (forward tapered fairing & flush sapphire LED).
   - Ultra-flush twin curved clamshell doors (`HatchPivot_L/R`) hugging the curved crown seamlessly at `0°` and swinging smoothly OUTWARD toward `-Y` (`0° -> 105°`, tested to `110°`) with zero hull clipping on flat walls and `1.25–5.0 m` cylinders!

2. **Inline Stack Wafers (`PRS-I06 'Zephyr'` `0.625 × 0.14 m` & `PRS-I12 'Alize'` `1.25 × 0.20 m`):**
   - Keep ultra-slim machined stack wafers (`0.66 m` clear `FreeIva` bore on `1.25 m`, bolted top/bottom gunmetal flanges, compact crescent mortar bay, rounded 316 stainless fairlead roller on the upper bay mouth).
   - **MANDATORY INLINE FIX:** Anchor `CanopyRoot` directly at the **open bay mouth fairlead** `(0, fairlead_y_m, fairlead_z_m)` in Blender (NOT at `(0,0,0)` wafer center!) so the riser physically emerges straight out of the actual open bay mouth regardless of `ModuleParachute` roll, clearing `dockingPort2` cleanly (`>= 20 mm` base, `>= 180 mm` top capture rim).

3. **ZERO Coplanar Faces / ZERO Z-Fighting / Clean Bake-Ready Topology:**
   - Eliminate EVERY overlapping floor box, duplicate inner bay wall, and `0.25 mm` floating accent strip. Every distinct sub-mesh (`HousingBody`, `RiserBayInterior`, `HatchCover_L/R`, `PackedCanopyBag`) must have watertight non-overlapping geometry with `>= 2 mm` clearance between distinct surfaces.
   - Use continuous welded smooth vertices (clean `EDGE_SPLIT` only on intended hard creases, smooth shading on curved crowns/fillets) AND proper non-overlapping 2D UV unwraps ready for **true per-part Cycles baking** in Phase 2 (ban the old 9-swatch-cube hack!).

4. **Authentic ReStock Craftsmanship & Orthogonal Role Trims:**
   - Calibrated ReStock materials: warm-neutral ceramic off-white (`sRGB ~190–196`, matte Smoothness `46–56/255`), satin-brushed gunmetal flanges & recessed bay hardware (`Smoothness 130–165/255`), crisp panel seams with micro-bevel highlights, recessed access frames, flush fastener/rivet rings, subtle neutral crevice AO, crisp aerospace stencils (`REPACK`, `PRS-R1`, `PRS-I12`), and saturated sapphire micro-LEDs.
   - Clean orthogonal Role Trim faces (`PRS_RoleTrimMat` — actual non-overlapping shell/collar/door polygons, NEVER floating overlays!) switching cleanly across **Main** (ReStock dusty cobalt Blue), **Drogue** (ReStock burnt Orange), and **Drag** (Amber-Yellow + Charcoal diagonal hazard chevrons), completely independent of **Housing Finish** (`ReStock White` / `Dark Thermal` / `Bare Metal`).
   - **Aesthetic Banned List:** ZERO flat single-tone fills, ZERO sharp un-filleted boxy slabs, ZERO bulky bulbous teardrops, ZERO coplanar Z-fighting faces or thin floating overlays, ZERO chalky over-bright white (`> 205` sRGB), ZERO floating ungrounded details.

## 3. Verification & Side-by-Side Cycles Parity Renders
*(Anti-over-testing guardrail: run each validation/render script ONCE per meaningful change — no recursive re-benchmarking loops.)*
1. Run `.venv/bin/python mods/OOPS_Parts/parachutes/test_kinematics.py` and confirm `100%` PASS (`0` door-hull collisions across `0..110°` on flat + `1.25–5.0 m` cylinders, `0` coplanar overlaps, verified radial `-Y` outward attach face matching `restock-parachute-radial-1.mu`, verified inline bay-mouth `CanopyRoot` & `dockingPort2` clearance).
2. Write `/home/schau/code/ksp/mods/OOPS_Parts/parachutes/render_reboot_parity.py` (Cycles CPU + `OPENIMAGEDENOISE` + `AgX`, Blender `4.2.9`) that imports **REAL** `restock-parachute-radial-1.mu` AND `restock-fueltank-125-2.mu` via `io_object_mu.import_mu(..., False, False)` wired with their real ReStock textures (`ref/restock-parachutes-1-rgb.png` / `.dds` + `ref/restock-fueltank-125-1-rgb.png` / `.dds`), and renders two high-res labeled contact sheets (use `ffmpeg` with `:expansion=none` for compositing/labels) into `/home/schau/code/ksp/mods/OOPS_Parts/parachutes/out/`:
   - **`reboot_parity_sheet.png`**: Side-by-side parity shots of `PRS-R1` (curved radial, Main Blue) mounted on the real ReStock 1.25m tank RIGHT NEXT TO the real imported `restock-parachute-radial-1.mu` (3/4 hero, side profile comparing slimness & organic curvature, open bay macro, underside/attach-face check, plus `PRS-I12` wafer stacked cleanly onto the ReStock 1.25m tank with closed & open bay + riser emerging directly out of the open bay mouth).
   - **`reboot_variants_sheet.png`**: All 3 role trims on curved `PRS-R1`/`R2` (Main Blue / Drogue Orange / Drag Yellow-Black hazard) + all 3 housing finishes (`ReStock White` / `Dark Thermal` / `Bare Metal`) + close-up of the saturated sapphire micro-LED states (Green / Blue / Orange / Red) + 4-part family lineup (`PRS-I06`, `PRS-I12`, `PRS-R1`, `PRS-R2`).
3. **Visual Self-Critique:** Inspect BOTH rendered PNG sheets yourself with `Read` (native vision). Compare honestly against `ref/restock-parachutes-1-rgb.png` and `ref/restock-fueltank-125-1-rgb.png`. If silhouette curvature, ReStock color/smoothness match, surface detail richness, or clearances look weak, refine once and re-render.

## 4. Final Output Format
Keep your final response concise (`<= 25` lines): list changed files, `test_kinematics.py` pass metrics, exact rendered PNG paths, and your honest visual self-critique.
