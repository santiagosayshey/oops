# Phase 1 Geometry Revision — ALR-06 'Surveyor' (`0.625 m`) Compact & Stocky Re-Proportioning

Operator reviewed Phase 1 across all 6 legs and approved the mechanical layout/kinematics, with one clear silhouette/proportion fix needed for **ALR-06 'Surveyor'** before advancing to Phase 2:

> **Operator feedback:** "the 06 is just way too long and lanky imo." Across the family, legs were sized too conservatively for oversized engines — be slightly more aggressive on engine clearance and give the legs stockier, more substantial NASA Phoenix micro-probe proportions matching `mods/OOPS_Parts/alr_v2/renders/alr06/alr06_deployed.jpg`.

Update `mods/OOPS_Parts/alr_v2/alr06/` (`kinematics.py`, `test_kinematics.py`, `collar.py`, `primary_leg.py`, `actuator.py`, `footpad.py`, `builder.py`) and re-render all 3 Phase 1 deliverables.

## Required Geometry & Kinematic Changes
1. **Shorten & Compact Significantly (Kill the Lanky Stilts):**
   - Bring leg lengths down from `L_STOWED = 0.475 m` / `L_DEPLOYED = 0.800 m` (`+138 mm` excess under Spark) to compact, snappy Phoenix micro-probe proportions:
     - **`L_STOWED ≈ 0.34–0.38 m`** (compact vertical stow hugging the `0.625 m` probe hull)
     - **`L_DEPLOYED ≈ 0.55–0.62 m`**
     - Target **`~35–60 mm` crisp ground clearance beneath the `48-7S 'Spark'` nozzle (`Z = -0.400 m`)** at `100%` Nominal Deployed (`sole Z ≈ -0.435` to `-0.460 m`, which also clears `LV-1 'Ant'` `-0.282 m` by `> 150 mm`).
   - Adjust telescoping tube/rod lengths cleanly so both main leg and twin V-braces still maintain solid internal engagement (`>= 30–35 mm` at max extension) and non-bottom-out margin (`>= 10 mm` at full retraction).
2. **Bulk Up Members & Footpads for Strong KSP Camera Readability:**
   - **Outer upper telescoping tube OD:** increase from `26 mm` to **`~32–36 mm`** (e.g. `34 mm` OD), keeping it **bare uniform `Slate Gunmetal` with ZERO accordion bellows, ZERO coil springs, ZERO silver band** (`kinematics_spec.md` §2.1).
   - **Inner muted titanium piston rod OD:** increase from `15 mm` to **`~18–20 mm`** (e.g. `19 mm` OD).
   - **Twin inverted-tripod V-brace struts:** increase outer sleeve OD from `13 mm` to **`~15–17 mm`** (e.g. `16 mm` OD) and inner sliding rod OD to **`~10–11 mm`**, with beefier mid-span locking collars and Heim rod-ends.
   - **Circular Phoenix micro-dish footpads:** bump from `75 mm` OD to **`~95–110 mm` OD** (e.g. `102–106 mm` OD) with crisp rolled rim, 8 shallow radial stiffening ribs, thin matte dark charcoal contact sole, and appropriately scaled miniature spherical ball-joint ankle hub & neck.
   - **Rimless bottom-edge lugs:** scale clevis ears, pins, and conformal 4-bolt pads proportionally for the thicker `~34 mm` tube and `~16 mm` V-braces — keeping **ZERO circular collar ring**, **ZERO upper tank latches**, and **ZERO hardware below `Z = 0.000 m`** when stowed.
   - **Stowed clearance polish:** Tune main hinge radial offset `A_x`, ankle neck `PAD_DROP`, and V-brace lug cheek clearances so:
     - Outward-rotated (`90°`) stowed footpads (`sole inward -X`, `ribbed top outward +X`) keep `>= 4.0 mm` clearance from BOTH the `R = 0.3125 m` tank cylinder AND the thicker inner piston rod / outer barrel.
     - At `0%` stowed, the retracted V-brace outer sleeve shoulder keeps clean **`>= 4.0 mm` visible clearance** past the upper-inner corner of the V-brace lug cheek (tightening the minor macro-view closeness noted in Phase 1 QA).
     - `3-Leg` (default), `4-Leg`, and `6-Leg` modes all remain 100% collision-free with `>= 20 mm` lug-to-lug clearance in `6-Leg` mode.
3. **Clean Single Monotonic Deploy Sweep (`0%` Stowed -> `100%` Nominal Full Deployed):**
   - Replace the old `75% Nominal / 100% Steep` split with a single clean monotonic sweep where **`100%` IS the nominal full-deployed Phoenix stance (`~46°–48°` from `-Z`)**, so VAB default `Deploy Limit = 100%` spawns directly into the ideal nominal stance!
   - Timeline:
     - **`t = 0.00` (`0%` Stowed):** Folded straight vertical (`0°` from `+Z`), retracted to `L_STOWED`, footpads rotated `90°` outward, zero overhang below `Z = 0`.
     - **`t = 0.00 -> 0.70`:** Smooth monotonic swing outward & downward from `0°` (`+Z`) to **`~60°` from `-Z` (Wide stance)** while telescoping smoothly out to `L_DEPLOYED` and rolling footpads around the free tip to dead horizontal (`-Z`).
     - **`t = 0.70` (`~60°` Wide) -> `t = 1.00` (`~46°–48°` Nominal Full Deployed):** Smooth monotonic sweep to the crisp `~46°–48°` nominal stance at `t = 1.00`, keeping footpad soles **dead horizontal (`(0, 0, -1)`, `< 0.05°` tilt)** continuously across `t ∈ [0.70, 1.00]` for `Deploy Limit` stance tuning!
   - Keep `UpperTube` local `+Z` strictly along the telescoping leg axis (`hinge A -> ankle P`) and keep the 8 shared leg transforms `[0°, 60°, 90°, 120°, 180°, 240°, 270°, 300°]` with `3 Legs` default (`[0°, 120°, 240°]`).

## Verification & Re-Render Deliverables (strictly in `mods/OOPS_Parts/alr_v2/alr06/out/`)
1. Run `.venv/bin/python mods/OOPS_Parts/alr_v2/alr06/test_kinematics.py` — MUST pass `0` errors (`0` collisions, `0` coplanar overlaps, `>= 2.0 mm` clearances everywhere, `>= 4.0 mm` stowed footpad-to-tank & footpad-to-rod clearance, `0` stow overhang below `Z = 0`, verified `35–60 mm` Spark clearance at `100%` Nominal, verified `0.00°` sole tilt across `70%..100%`, poly budget `<= 3,000` tris/leg).
2. Re-render via Blender `4.2.9 LTS` (`/home/schau/.local/bin/blender -t 3`, `scene.render.threads_mode = 'FIXED'; scene.render.threads = 3`, Cycles CPU + `OPENIMAGEDENOISE` + `AgX`):
   - `out/phase1_overview.png` — Showcase **`100%` Deployed Nominal (`~46–48°`)** 3/4 + Side (with `Spark` clearance callout) + Underside Nozzle view, **`0%` Stowed** 3/4 + Side, plus **`35%` Mid-Swing**, **`70%` Wide (`60°`)**, and **`6-Leg` check** (match studio background tone consistently across panels to eliminate brightness seams).
   - `out/phase1_closeups.png` — 4 crisp macro panels: Footpad & Ankle Deployed (`100%`) & Stowed (`0%`), Rimless Lugs & V-Brace Hinges Deployed (`100%`) & Stowed (`0%`).
   - `out/phase1_anim.gif` — Smooth `640×480` ping-pong GIF (`0% Stowed <-> 100% Deployed Nominal`, `/usr/bin/ffmpeg` 2-pass `palettegen`/`paletteuse`, `:expansion=none` on all `drawtext` filters) mounted on the `0.625 m` reference tank + `Spark` engine bell.
3. Visually inspect `phase1_overview.png`, `phase1_closeups.png`, and key extracted GIF frames via `Read` before finishing, clean up any temp `_work` folder, and keep `.venv/bin/python tools/lint.py` at `0/0`.
4. **Hard boundaries:** Only modify files inside `mods/OOPS_Parts/alr_v2/alr06/`. Never touch live `GameData/`, `saves/`, `.craft`, `git`, or any sibling leg folder.
