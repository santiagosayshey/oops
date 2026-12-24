# Phase 1 Surgical Fix Pass — ALR-25 'Insight' (`--resume`)

Independent Photo Analyst QA verified **0 clipping, 0 floating parts, 0 Z-fighting**, `test_kinematics.py` (`0` errors), and gave **PASS** on the curved-lip skid-shoe footpad, 2-phase strut unlatch/tuck sequence, `0` below-rim stow overhang, and GIF caption bars.

Fix these **4 exact concrete defects** reported by the Photo Analyst, re-run `test_kinematics.py` (`0` errors), re-render ONLY the affected Phase 1 deliverables (`phase1_overview.png`, `phase1_closeups.png`, `phase1_anim.gif`) ONCE, and inspect every updated PNG via `Read` before finishing:

## Defect D1 — Stowed Clamshell Flushness & Open Top Bay Gap (`t = 0.0`)
- **Observed defect:** At `0%` Stowed, the clamshell outer crown sits `~163 mm` proud of `R_TANK = 1.250 m` (stepping noticeably proud on side ortho) and leaves a `~170 mm` open dark rectangular bay gap above the rounded bullet nose beneath the top flanged ring.
- **Required fix:**
  1. Deepen the recessed vertical bay inward (`BAY_FLOOR` from `1.040` to `~0.980–0.990 m`) and shift the stowed carriage/arm/clamshell base inward so the stowed clamshell outer blister sits sleek and low-profile (`~65–85 mm` max crown beyond `R_TANK = 1.250 m`, side edges seating **flush** inside the vertical bay trim rails at `R ≈ 1.245–1.250 m` — no abrupt proud wall step!).
  2. Eliminate the open dark rectangular hole above the stowed bullet nose: raise `HINGE_Z_STOW` / extend the bullet nose upward and/or add a contoured ceramic-white & gunmetal upper bay header shroud beneath the top ring (with a neat central clevis slot matching `alr25_stowed.jpg`) so the rounded bullet nose closes cleanly right under the upper hinge clevis with zero dark gap at `0%`.
  3. Keep strictly `0` hardware below `Z_bot = -1.000 m` (`z_min_stowed >= -0.975 m`).

## Defect D2 — Make Upper Hinge Clevis & Vertical Bay Guide Rails Clearly Visible (`t = 1.0` & `0.60`)
- **Observed defect:** At `100%` Deployed and `60%` Unlatched (especially `phase1_closeups.png` Panel 3), the upper bullet nose disappears into a dark vertical trench with no visually readable hinge trunnion, clevis yoke, pivot pin, or vertical bay guide rails connecting the leg into the bay; also clamshells sit low (~40% tank height) leaving ~55–60% empty bay above.
- **Required fix:**
  1. Raise `HINGE_Z_DEP` modestly (e.g., from `-0.320 m` to `~ -0.200..-0.240 m`, keeping `drop_below_aft_rim >= 1.98 m` clearing both `Poodle` `1.50 m` and `Skipper Bare` `1.945 m` cleanly!).
  2. Upgrade the visible upper bay connection: machine prominent **satin-alloy (`pin`/`band`) twin vertical guide rails** with bolted rail clamps running the bay walls, add a sculpted **circular bay pivot/lock boss** on the bay frame (matching `alr25_deployed.jpg`), and sculpt a bold gunmetal **carriage clevis yoke + exposed satin stainless hinge pin** gripping the clamshell's machined upper hinge lug cutout so the load path from tank bay -> guide rail -> carriage -> clevis pin -> clamshell/cantilever is 100% legible in `phase1_overview.png` Panels 1–3 and `phase1_closeups.png` Panel 3.

## Defect D3 — Lower Pleated-Bellows Shock Strut Anchor & Proportions (`alr25_deployed.jpg` Fidelity)
- **Observed defect:** The shock strut attaches mid-arm (`STRUT_D = 0.400 m` above the knee pin) rather than near the circular knee hub, keeping the strut narrow and hiding most of the bright chrome piston rod from side view.
- **Required fix:**
  1. Move the strut's cantilever attachment clevis lug down closer to the **aft knee housing** (`STRUT_D ≈ 0.14–0.20 m` above the knee pin, forming a bolder, more open diagonal triangle beneath the upper arm matching `alr25_deployed.jpg`!).
  2. Thicken the shock strut hardware to heroic ReStock proportions (`R_BELLOWS ≈ 0.088–0.095 m`, `R_COLLAR ≈ 0.068–0.074 m`, `R_ROD ≈ 0.032–0.036 m`) and ensure that at `t = 1.0` Deployed, the **upper half** (from the recessed bottom-ring socket) displays the dark pleated rubber bellows while the **lower/knee half** clearly exposes a generous span of **bright chrome piston rod** entering the aft knee clevis lug!
  3. Verify mathematically in `test_kinematics.py` (`0` errors, `>= 2.0 mm` clearance) that this chunkier strut still telescopes completely short, unlatches cleanly from the empty bottom-ring socket at `t = 0.60`, folds flat inside the hollow clamshell cavity, and stows flush at `t = 0.0` with `0` collisions and positive stage overlaps.

## Defect D4 — `phase1_overview.png` Panel 6 Underside Framing & Label Overlap
- **Observed defect:** In Panel 6, overlaid `2x/3x/4x` text labels (`3x-2`, `4x-2`, `4x-1`, `3x-1`) collide with colored clearance circles, and the 12/6 o'clock deployed footpads are cropped at the top/bottom borders.
- **Required fix:**
  1. Pull the Panel 6 underside orthographic camera back enough that all 4 deployed footpads fit 100% inside the frame with comfortable margin.
  2. Stagger or clean up the `1x / 2x / 3x / 4x` mount annotations (e.g., clean corner color-key legend + minimal non-overlapping center dots/markers with clean radial callouts) so ZERO text overlaps any circle or line.

## Hard Constraints (Keep Unchanged)
- Keep all Blender runs at **`-t 3`** (`scene.render.threads_mode = 'FIXED'; scene.render.threads = 3`), Cycles CPU + `OPENIMAGEDENOISE` + `AgX`, lean sample counts.
- Keep `:expansion=none` on every `/usr/bin/ffmpeg` `drawtext` filter.
- Keep ALL files strictly inside `mods/OOPS_Parts/alr_v2/alr25/`. Never touch `GameData/`, `git`, or sibling leg folders.
- Run `test_kinematics.py` (`0` errors), render `phase1_overview.png`, `phase1_closeups.png`, and `phase1_anim.gif` ONCE, inspect all updated PNGs (plus extracted `100%`/`60%`/`0%` GIF frames) via `Read` to verify all 4 defects are resolved, and end with a concise numeric summary (including active 4-leg tri count).
