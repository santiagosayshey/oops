# Phase 1 Geometry Revision (`p1_fix`) — `ALR-50 'Altair'` (`5.00 m`, `oops-alr-500`)

The operator reviewed Phase 1 across all 6 ALR v2 legs and requested a concrete Phase 1 geometry overhaul for **ALR-50 'Altair'** before moving to Phase 2. Your 3-stage SpaceX kinematics, rigid oblique-sole math, 8-transform `3/4/6` layout, and `EngineMount` validation are solid — now reshape the proportions, blade taper, pusher bulk, and recessed bays to match the operator's exact silhouette vision.

## Operator Feedback (Authoritative Direction)
- **Global:** Legs feel slightly too thin and slightly over-long from conservative worst-case engine clearances — be more aggressive on clearance and noticeably bulkier.
- **ALR-50 specific:** *"the 50, similar to the 18 just feels a bit too thin and not bulky enough. if possible, the little leg compartments would be nice if we could get them slightly more futuristic and curved? rather than a small compartment? and the bottom leg covers could be wider and get thinner as they lengthen like in the concept images?"*

## Required Geometry & Proportions Changes (`mods/OOPS_Parts/alr_v2/alr50/`)

### 1. Much Bulkier, Wider-at-Root Tapering Starship Blade-Beam Leg Covers
Re-inspect `mods/OOPS_Parts/alr_v2/renders/alr50/alr50_deployed.jpg` and `alr50_stowed.jpg` (for the wide lower leg cover flaring smoothly narrower up the span — keeping `kinematics_spec.md`'s rigid single-mesh flush stow law):
- **Dramatically wider armored lower leg cover / blade root tapering sleekly toward the tip:**
  - Increase blade root width from the skinny `0.58 m` (`half_w = 0.290 m`) up to **`~0.94–1.04 m` total width** (`half_w ≈ 0.47–0.52 m`) at the wide lower aerodynamic cover / aft hinge zone!
  - Sculpt a continuous, sleek, curved aerodynamic taper as the blade lengthens: flaring wide at the lower cover (`~0.96–1.02 m`), sweeping gracefully inward along a curved/faceted fuselage-hugging profile through mid-span (`~0.62–0.70 m`), and tapering down to a crisp **`~0.44–0.50 m`** width near the oblique tip! (Ratio `~2.1:1` root-to-tip instead of a flat straight plank!)
  - Verify `6`-leg clearance: at `R = 2.50 m` (`60°` spacing, `2.50 m` chord / `2.62 m` arc), a `~1.00 m` wide root still leaves `~1.50 m` of smooth hull between adjacent legs — assert `6`-leg clearance in `test_kinematics.py`.
- **Noticeably deeper, chunkier armored blade cross-section:**
  - Thicken blade radial depth (`T_N_OUT`) from `0.43–0.56 m` to **`~0.66–0.74 m` at the armored lower root** tapering smoothly to **`~0.46–0.52 m` near the tip**, with bold sculpted chamfered ceramic-white side fairing cheeks, broad matte-charcoal carbon-TPS outer spine, and deep sculpted inner U-trough + recessed pusher saddle pocket.
- **Keep the exact rigid straight oblique-cut flat horizontal matte-charcoal sole:**
  - Zero ankle joint, zero detached shoe, zero inward hook. Scale the sole thickness (`~70–80 mm`) and beveled charcoal grip ribs cleanly to match the beefier blade section, keeping exact `(0, 0, -1)` flat ground contact at `100%` Deployed and automatic `~45°–48°` aerodynamic leading-edge nose ramp at `0%` Stowed.

### 2. Shorter, Chunkier, More Aggressive Length & Tank Proportions
- Trim excess leg length from `L_BLADE = 4.950 m` down to **`~4.15–4.35 m`** (and trim integrated aft tank height `H_TANK` proportionally from `5.650 m` down to **`~4.85–5.05 m`**, `~0.97–1.01D` chunky booster module proportions — update `FuelType` volumes/dry mass proportionally while keeping `0` overhang below `Z_aft` and a clean `~0.25–0.30 m` upper collar above the stowed leading-edge ramp).
- Target deployed ground drop **`~2.35–2.55 m` below `Z_aft`** at `θ_dep ≈ 45°–48°`:
  - Aggressive, confident clearance under `Vector` (`1.75 m` -> `+0.60–0.80 m` ground clearance) and `Mainsail`/`Mastodon` compact clusters (`2.20–2.40 m` -> clean positive clearance), with a planted `~10.8–11.4 m` stance diameter.
  - Together with the `~1.0 m` wide lower cover and `~0.70 m` armored depth, the blade aspect ratio becomes an unmistakable, bold **`~4.2:1` Starship aero-blade** instead of a thin `8.5:1` stick!

### 3. Larger, Sculpted, Curved Futuristic Recessed Leg & Actuator Bays + Beefier Pushers
Replace the small boxy rectangular wall cutouts (`POCKET_HALF_W = 0.195 m`, tiny `25 mm` corners) with **sweeping, curved, futuristic recessed bays**:
- **Curved Futuristic Upper Actuator Bay Pocket & Top-Hinged Curved Door/Frame:**
  - Enlarge and reshape the upper actuator pocket (`half_w ≈ 0.28–0.33 m` tapering/sweeping organically into multi-segment **curved arch / elliptical-ogive upper and lower ends** — 6–8 smooth curved segments around each arched end, ZERO sharp boxy rectangle!) with chamfered recessed perimeter bezels and curved internal structural bulkhead ribs.
  - Shape the **top-hinged flush actuator bay door/frame** (`COVER_R = R_TANK - 0.001`) to match that exact sweeping curved arch/teardrop-capsule contour so it looks like a bespoke futuristic Starship mechanical bay door when swung open (`100%` / `70%`) and seals dead-flush at `45%`!
  - **Crucial coverage invariant:** Ensure the wider tapering stowed blade-beam STILL overlaps 100% of the curved upper bay perimeter with `>= 25 mm` margin all around at `0%` Stowed (blade completely covers the closed curved bay underneath!).
- **Sweeping Curved Aft Hinge Bay:**
  - Widen and sculpt the recessed aft hinge bay inside the matte-charcoal aft skirt (`BAY_HALF_W ≈ 0.48–0.52 m`) with **smooth curved arch shoulders** sweeping gracefully upward into the fuselage transition, framing the wider armored blade root and heavy twin-ear clevis yokes cleanly.
- **Noticeably Beefier Shrouded Twin-Stage Hydraulic Pushers:**
  - Take advantage of the wider, deeper curved actuator bay to beef up the pusher hardware dramatically (`BARREL_R ≈ 0.155–0.175 m`, `SHROUD_R ≈ 0.180–0.200 m`, `SLEEVE_R ≈ 0.120–0.135 m`, `ROD_R ≈ 0.088–0.098 m`, beefier machined clevis eye & saddle cheeks) so the hydraulic pusher looks heavy-duty and fills the futuristic curved bay purposefully (matching the visual authority of `alr50_deployed.jpg`), while still retracting 100% cleanly inside the top-hinged frame during Stage 1 (`100% -> 70%`)!

## 4. Verification & Deliverables (Same Paths, Lean `-t 3` Render)
1. Update `kinematics.py` and `test_kinematics.py`, and run `.venv/bin/python mods/OOPS_Parts/alr_v2/alr50/test_kinematics.py` — MUST PASS `0` errors across all checks (121-step collision-free 3-stage sweep, `>= 2.0 mm` clearances, `0` coplanar faces, 100% curved bay coverage when stowed, `0` below-aft-rim overhang, exact rigid oblique sole normal, 8-transform `3/4/6` spacing including `6`-leg wide-root clearance, and all `6` `EngineMount` patterns `1x/4x/5x/7x/9x/13x`).
2. Update `collar.py`, `primary_leg.py`, `actuator.py`, `footpad.py`, `builder.py`, and `render_phase1.py` (keep active 4-leg polycount `<= 16,000` tris and serialized `<= 65,000` tris; also nudge the GIF camera framing slightly back/up so the upper white tank rim isn't slightly clipped at the top of `phase1_anim.gif`!).
3. Re-render once via `/home/schau/.local/bin/blender -t 3 --background --python-exit-code 1 --python mods/OOPS_Parts/alr_v2/alr50/render_phase1.py` (`threads_mode = 'FIXED'`, `threads = 3`, Cycles CPU + `OPENIMAGEDENOISE` + `AgX`), overwriting:
   - `mods/OOPS_Parts/alr_v2/alr50/out/phase1_overview.png`
   - `mods/OOPS_Parts/alr_v2/alr50/out/phase1_closeups.png`
   - `mods/OOPS_Parts/alr_v2/alr50/out/phase1_anim.gif`
4. Inspect `phase1_overview.png`, `phase1_closeups.png`, and `out/raw/gif_check.png` directly via `Read` before finishing to confirm the new wide tapering blades, curved futuristic bays, beefier pushers, and zero clipping/overhang.
5. **Hard Boundaries:** Touch ONLY files inside `mods/OOPS_Parts/alr_v2/alr50/`. NEVER touch live `GameData/`, `saves/`, `.craft`, `git`, or any other leg folder.
