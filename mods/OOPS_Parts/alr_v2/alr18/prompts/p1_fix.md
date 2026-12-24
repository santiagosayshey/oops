# Phase 1 Major Geometry & Kinematics Revision — ALR-18 'Phoenix' (`1.875 m`, `oops-alr-1875`)

Operator reviewed Phase 1 across all 6 legs and requested a **major bulk, length, and second-lower-hinge revision** on `ALR-18 'Phoenix'` before moving to Phase 2, combined with the 5 Photo Analyst fixes from the first build.

**Operator verbatim feedback:**
- Global: *"Legs feel slightly too thin/long from conservative worst-case engine clearances; be slightly more aggressive and bulkier."*
- ALR-18 specific: *"the 18 feels slightly too long, and doesnt have the second lower hinge (that the 25 correctly implemented) and are in the concept images. its also just not bulky enough like the concept images."*

Re-read `mods/OOPS_Parts/alr_v2/renders/alr18/alr18_deployed.jpg` (1:1 authoritative silhouette/proportions) AND inspect `mods/OOPS_Parts/alr_v2/alr25/kinematics.py` + `mods/OOPS_Parts/alr_v2/alr25/out/phase1_closeups.png` (reference for how ALR-25 implemented the heavy circular-boss forked knee hinge) via `Read` before editing.

---

## Mandatory Changes (Implement ALL 6 Cleanly in One Pass)

### 1. Add the Second Lower Hinge (Heavy Forked Knee Knuckle `K` + Chunky Fluted Lower Shank)
- Replace the single straight `2.35 m` beam with the authentic **2-segment dogleg leg** shown in `alr18_deployed.jpg` and implemented on `ALR-25`:
  - **Joint 1 — Hip Trunnion (`H`):** Heavy circular pin straddled between the tall twin-gusset bolted wall trunnion cheeks (`CHEEK_Y` widened cleanly for the bulkier arm, maintaining `>= 10 mm` side clearance).
  - **Segment 1 — Short, Chunky Upper CNC-Milled Cantilever Arm (`H -> K`):** Shorten drastically from `2.35 m` to **`L_UPPER ≈ 1.32–1.42 m`**, deployed at **`θ_upper ≈ 36°–40°`** outward from `-Z`. Ends distally in a **heavy forked twin-ear U-clevis** holding the knee pin `K`.
  - **Joint 2 — THE SECOND LOWER HINGE (Heavy Forked Knee Knuckle `K`):** Prominent machined circular knuckle boss + transverse steel pin & end caps straddled inside the upper arm's lower U-clevis.
  - **Segment 2 — Chunky Fluted Lower Shank (`K -> A`):** Stout fluted/octagonal machined lower leg column (`L_SHANK ≈ 0.36–0.44 m`, `~145–165 mm` wide/thick) bending sharply downward at the knee hinge `K` to **`φ_lower ≈ 6°–10°` off vertical** when deployed (creating the unmistakable **`~28°–32°` dogleg bend** of `alr18_deployed.jpg` and `ALR-25`!).
  - **Joint 3 — Ankle Gimbal (`A`):** Keeps the heavy beveled octagonal footpad dead horizontal (`0°` ground plane) across deployed/Phase 1, and rotates the exact rigid footpad + pleated boot **`90°` outward** when stowed (`0%`).
- **2-Phase Kinematics with Knee Hinge `K` (Retract `100% -> 0%`, Deploy `0% -> 100%`):**
  - **Deployed (`100%`):** Upper arm at `~36°–40°`, lower shank bent downward at knee `K` to `~6°–10°` off vertical, single oversized lower bellows strut latched in collar receiver socket `S` and pinned to the inboard knee-end lug `C`, footpad dead horizontal.
  - **Phase 1 (`100% -> 60%` — Unlatch & Tuck Strut):** Quick-release eye `E` disconnects cleanly from collar receiver socket `S` (leaving `S` visibly empty), bellows housing slides down over the chrome rod (`L_tucked ≈ 0.56–0.65 m`, hiding the chrome rod), and strut pivots flat against the **underside spine** of the upper arm.
  - **Phase 2 (`60% -> 0%` — Flip Vertical & Straighten Knee):** Upper arm + tucked-flat bellows flips straight upward (`0°` dead vertical) cleanly between the straddling gusset cheeks (placing the fat retracted bellows + downward-pointing free eye `E` flat on the **outer front spine `+R`**). Simultaneously, the **knee hinge `K` smoothly straightens out (`~30° -> 0°`)** so the chunky fluted lower shank aligns straight vertical above the upper arm along the `1.875 m` tank wall, while the **ankle `A`** rotates the exact rigid octagonal footpad + tall conical boot `90°` outward (ribbed top face outward `+R`, dark waffle sole inward `-R` parallel to tank with `>= 15 mm` tank clearance and `>= 12 mm` shank/arm clearance!).

### 2. Shorten & Dramatically Bulk Up Overall Proportions (Match `alr18_deployed.jpg`)
- **Aggressive, Punchy Stance & Reach (NOT spindly):**
  - Target deployed vertical drop **`z_sole ≈ -1.32 to -1.42 m`** (`~1.30–1.40 m` below `Z = -0.018 m` collar bottom, down from the overly lanky `-1.62 m`!), with opposite-pad center span **`~2.05–2.25×` tank diameter** (`~3.85–4.20 m`, matching `alr18_deployed.jpg`'s `~2.0–2.2×`!) and compact stowed top height **`stowed_top_z ≈ 2.45–2.65 m`** (down from `3.03 m`!).
  - Replace the oversized `1.48 m` reference nozzle in `builder.py` with a realistic compact `1.875 m` vacuum lander bell (`NOZZLE_HEIGHT ≈ 1.05 m` below `Z = -0.018 m`, e.g., `Terrier`/`Kodiak`-class compact lander bell) so the deployed renders show a crisp, authentic **`~250–330 mm` ground clearance** matching `alr18_deployed.jpg`!
- **Chunky CNC-Milled Upper Cantilever Arm (`~215–240 mm` wide × `~160–185 mm` deep):**
  - Dramatically thicken the billet twin-rail box beam so it reads bold, heavy, and muscular at both vehicle and macro distances (slenderness ratio `~5.5:1` instead of `13:1`!).
  - Replace the 5 slim outer pockets / 5 side pockets with **exactly 3 bold, deeply CNC-milled rectangular lightening pockets** on the outer/top face (below the distinct muted light-grey upper structural band) and **2 bold elongated pockets** on each side flank, framed by thick chamfered structural rails (`10–12 mm` bevels).

### 3. Upsize & Re-Anchor the Single Oversized Pleated-Bellows Shock Strut Near the Knee
- Move the strut's arm-side clevis lug `C` down toward the **lower knee end of the upper arm** (`~78–88%` of `L_UPPER`, right behind/just above the knee fork `K`, matching `alr18_deployed.jpg` and `ALR-25`!).
- Beef up the single lower hydraulic shock strut dramatically: **`~140–160 mm` OD (`BELLOWS_R ≈ 0.070–0.080 m`)** deeply ribbed 8-pleat charcoal rubber bellows covering the upper ~55–60% when deployed + thick exposed bright chrome piston rod (`~55–65 mm` OD) covering the lower ~35–40%, deployed length **`~0.85–0.98 m`**, tucked length **`~0.55–0.65 m`**.
- Keep `z_H` high enough relative to `z_S` (e.g., `z_H ≈ +0.48–0.54 m`, `z_S ≈ +0.055–0.065 m`) so the deployed load triangle maintains a strong structural angle **`STRUT_ANGLE >= 18°`**!

### 4. Lift Quick-Release Receiver Sockets Strictly Above Bottom Wrap-Collar Rim (`0` Overhang)
- Raise the bottom wrap-collar height slightly (`COLLAR_Z = (-0.018, ~0.230 m)`) for chunkier presence matching `alr18_deployed.jpg`, and seat the quick-release receiver sockets cleanly ON the ribbed collar wall (`S_z ≈ +0.055–0.065 m`, `SOCKET_ROOT_Z[0] >= +0.012 m`, lowest lug point `>= +0.018 m`) so the flat horizontal bottom collar rim (`Z = -0.018 m`) is **100% clean, flat, and unbroken** with strictly ZERO socket ears or ribs dipping near or below it.
- Enforce an explicit assertion in `test_kinematics.py` verifying every receiver socket vertex/profile point satisfies `z >= COLLAR_Z[0] + 0.018`!

### 5. Tall Conical Pleated Charcoal Ankle Boot & Bold Beveled Octagonal Footpad
- Nearly double the conical pleated charcoal rubber ankle dust boot height to **`~115–135 mm`** (`5–6` bold flared conical pleats tapering cleanly from the octagonal pad pedestal up to the fluted lower shank's ankle collar, `H_ANKLE ≈ 0.190–0.210 m`), so it reads unmistakably at vehicle scale just like `alr18_deployed.jpg`.
- Beef up the unpainted `Slate Gunmetal` beveled octagonal footpad to **`~460–500 mm` across flats (`PAD_HALF ≈ 0.230–0.250 m`)** and **`~68–78 mm` thick** (chunky 8 radial top ribs, 8 deep pockets, corner bolts, thick dark notched-edge waffle rubber sole).
- Verify exact rigid `90°` outward stow orientation at `0%` with `>= 15 mm` sole-to-tank clearance and `>= 12 mm` pad-to-shank/arm clearance across the entire `60% -> 0%` sweep!

### 6. Braided Hose Clearance & Overview Camera Framing
- Route the curved dark braided hydraulic hose cleanly along the upper arm flank from a mid/lower-arm junction block (`~60–70%` down upper arm) to the fixed strut-base swivel manifold at `C`, keeping **`>= 15–20 mm`** daylight clearance from the silver bellows gland collar across `0%..100%` (zero grazing in Deployed closeup!).
- Pull the `DEPLOYED 100% (3/4)` and `PHASE 1 UNLATCHED 60% (3/4)` overview cameras back ~10% so the front octagonal footpad has generous studio-floor breathing room at the bottom of the frame.

---

## Verification & Deliverables (Keep Blender `-t 3`, Cycles CPU + `OPENIMAGEDENOISE` + `AgX`)
1. Update `kinematics.py`, `test_kinematics.py`, `collar.py`, `primary_leg.py`, `actuator.py`, `footpad.py`, and `builder.py` strictly inside `mods/OOPS_Parts/alr_v2/alr18/`. Keep active 4-leg poly count **`<= 16,000` tris**.
2. Run `.venv/bin/python mods/OOPS_Parts/alr_v2/alr18/test_kinematics.py` and verify **0 failures**, `0` collisions across `0%..100%` (including knee hinge, lower shank, bellows, hose, footpad, tank, gusset cheeks, socket, and 6-leg spacing), `0` coplanar overlaps, `>= 2.0 mm` clearances everywhere, and `0` below-collar overhang (`socket min_z >= COLLAR_Z[0] + 0.018`).
3. Re-render once into `mods/OOPS_Parts/alr_v2/alr18/out/` (Blender `-t 3`):
   - `phase1_overview.png` (6-panel: Deployed 3/4, Deployed Side + Nozzle Clearance, Deployed Underside, Phase 1 Unlatched 60% 3/4, Stowed 3/4, Stowed Side)
   - `phase1_closeups.png` (4-panel: Footpad & Knee/Boot Deployed 100%, Footpad & Knee/Boot Stowed 0%, Collar Socket / Hinge / Bellows & Hose Deployed 100%, Empty Socket / Straddling Gusset / Outer-Spine Bellows Stowed 0%)
   - `phase1_anim.gif` (`640×480` 2-pass `ffmpeg` ping-pong GIF showing the full 2-phase cycle including knee straightening and footpad outward rotation, with `:expansion=none` captions)
4. Inspect ALL 3 updated outputs via `Read` (overview, closeups, and extracted GIF keyframes) before finishing, and print updated dimensions (`L_upper`, `L_shank`, `z_sole`, `span_ratio`, `strut_angle`, `stowed_top_z`, `stowed_outer_r`, worst clearances, active 4-leg tri count).
5. **Hard boundaries:** NEVER touch live KSP `GameData/`, `saves/`, `.craft`, `git`, or any folder outside `mods/OOPS_Parts/alr_v2/alr18/`.
