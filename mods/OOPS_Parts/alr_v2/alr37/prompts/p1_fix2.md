# Phase 1 Fix Pass 2 — ALR-37 'Intrepid' (`3.75 m`, `oops-alr-375`)

Operator **rejected** Phase 1 Revision 2 with direct feedback:
> *"37: not approved, it still has the wrong feet. please see `alr37_deployed.jpg` in the scratch folder to see the right leg orientation. the legs are also slightly too thin/flimsy- can they get a bit thicker?"*

**MANDATORY FIRST STEP (BEFORE EDITING ANY CODE):**
Call `Read` on BOTH authoritative reference images right now and study them side-by-side:
1. `/home/schau/code/ksp/scratch/alr_v2_concepts/alr37/alr37_deployed.jpg` (also at `mods/OOPS_Parts/alr_v2/renders/alr37/alr37_deployed.jpg`)
2. `/home/schau/code/ksp/scratch/alr_v2_concepts/alr37/alr37_stowed_8ribbed.jpg` (also at `mods/OOPS_Parts/alr_v2/renders/alr37/alr37_stowed_8ribbed.jpg`)

Every exact geometric miss vs those two reference images is itemized below. Fix ALL of them cleanly in one decisive pass.

---

## 1. [P0] Footpad, Pedestal, 4-Ring Bellows & Rounded White Leg-Tip Cheeks (`alr37_deployed.jpg` 1:1)

**Delete the wafer-thin octagonal pancake (`112 mm` tall, low thin tapered fins, thin `30 mm` sole) and bulky dark external U-clevis completely.** Rebuild `footpad.py` + leg tip in `primary_leg.py` 1:1 to `alr37_deployed.jpg`:
- **Planform & Height (~2× taller chunky heavy-booster footpad):**
  - Chunky **`~1.25:1` chamfered-corner octagon/rectangle** (radial long axis `~0.96–1.04 m` × tangential short axis `~0.76–0.84 m`, crisp `45°` corner chamfers).
  - Total pad height **`~190–215 mm`** (nearly **2×** thicker/taller than Rev 2's thin `112 mm` pancake!).
- **Deep Dished Basin + 8 Thick Straight-Walled Flush Ribs:**
  - Tall, heavy raised `Slate Gunmetal` outer perimeter wall forming a **deep dished basin** (`~115–130 mm` upper metal structure).
  - **8 thick, straight-walled structural ribs** (4 cardinal + 4 corner diagonals) rising **FLUSH to the very top of the raised perimeter wall** (NOT low thin sloping fins!), radiating cleanly out from a **tall circular central hub** sitting inside the deep basin.
- **Chunky Notched Dark Charcoal Rubber Sole (`~40%` of total pad height):**
  - Thick dark charcoal elastomeric sole **`~75–85 mm` tall** (`~40%` of total pad height!) carved with **deep, chunky square perimeter tread blocks** (NOT a thin `30 mm` trim strip with tiny teeth).
- **Tall Stepped Pedestal + Tall Conical 4-Ring Bellows + Sculpted Rounded WHITE Leg-Tip Cheeks:**
  - A **tall 2-tier stepped circular central pedestal** rising cleanly atop the hub.
  - A **tall symmetrical circular 4-ring conical charcoal rubber bellows** (~equal to pad height, bold distinct bellows pleats tapering smoothly upward to a dark top collar).
  - **Sculpted rounded WHITE ceramic leg-tip clevis cheeks** (`primary_leg.py`) enclosing the dark inner ankle cylinder/knuckle cleanly inside a neat center slot — **ELIMINATE** the flat-chopped beam end and **ELIMINATE** the ugly protruding dark boxy external U-clevis completely!
- Unpainted `Slate Gunmetal` metal + matte charcoal sole/bellows on the footpad (zero white paint on the footpad).

---

## 2. [P0] Stowed Footpad Orientation & Clean Stow Fold (`alr37_stowed_8ribbed.jpg`)

Study `/home/schau/code/ksp/scratch/alr_v2_concepts/alr37/alr37_stowed_8ribbed.jpg` carefully:
- At Stowed (`0%`), orient the **EXACT same 1:1 3D footpad mesh** with:
  - **Long axis VERTICAL** (parallel to tank wall),
  - **8-ribbed deep-basin face pointing cleanly OUTWARD away from the tank** (prominent, unobstructed, unmistakably reading the 8 thick flush ribs and deep basin!),
  - **Chunky notched dark sole facing INWARD** parallel to the tank skin.
- **Zero bulky dark U-clevis/bellows protruding outward in front of the 8-ribbed face:**
  - Articulate the **sculpted rounded WHITE beam tip + tall conical 4-ring bellows** cleanly into the footpad hub from the **lower/inner side** (nested neatly at the top of the stowed white beam, matching `alr37_stowed_8ribbed.jpg` where the stowed footpad rides cleanly at the upper tip of the leg with its 8-ribbed deep-basin face completely visible outward and ZERO bulky dark block sticking out over the front of the pad!).
  - Keep the stowed beam folding tight and nearly flush against the `3.75 m` tank wall (`0` below-collar overhang, `0` hull clipping across the full 3D footpad width, `0` leg/pad/bellows interpenetration across `0%..100%`, smooth monotonic ankle motion with zero weird snap/flip).

---

## 3. [P0] Much Thicker, Beefier Monolithic Concept D Box-Beams, Wider Lower-Slung Stance & Chunkier Pusher (`alr37_deployed.jpg`)

Operator feedback: *"the legs are also slightly too thin/flimsy- can they get a bit thicker?"*
- **Significantly thicker, armor-solid Concept D box-beams (less taper!):**
  - Increase beam width & radial depth decisively (`+35–45%` radial depth over Rev 2, gentler ~30% base-to-tip taper matching `alr37_deployed.jpg`):
    - **Root:** `~620–680 mm` wide × `~480–520 mm` deep
    - **Tip (rounded white clevis cheeks):** `~420–460 mm` wide × `~320–360 mm` deep
  - Bold thick beveled ceramic-white outer flanges framing **2 deep bold recessed trapezoidal side web pockets** per flank (matching `alr37_deployed.jpg`'s muscular truss ribs), heavy riveted matte-charcoal thermal spine plate on the lower/stowed-outer face, and beefy twin-ear lower pivot yokes on the heavy ribbed wrap-collar sized proportionally to the thicker `~640 mm` beam root.
- **Wider, lower-slung A-frame deployed stance (`~50°–54°` from vertical):**
  - Open the deployed stance angle from narrow steep `45°` stilts to a wide, planted, aggressive **`50°–54°` from `-Z`** matching `alr37_deployed.jpg`'s authoritative heavy-booster stance!
  - Tune leg length (`L_leg`) cleanly so deployed ground clearance beneath the `1.60 m`-long `5× Vector` booster engine cluster sits at a crisp, aggressive **`~250–350 mm`** (`Z_ground ≈ -1.85 to -1.95 m`).
- **Beefier stepped two-stage central hydraulic pusher (`+40–50%` diameter) + enlarged flush recessed upper wall pocket:**
  - Bulk up hydraulic diameters dramatically so the pusher looks capable of supporting a 100-ton orbital booster:
    - Outer barrel **`Ø 310–340 mm`** (`BARREL_R ≈ 0.155–0.170 m`, bold stepped gland collars `~Ø 355–385 mm`),
    - Mid-stage cylinder **`Ø 240–265 mm`**,
    - Bright satin steel inner rod **`Ø 170–190 mm`** (`~70%` of mid OD),
    - Clamped side hydraulic hard-line scaled proportionally.
  - **KEEP the flush recessed upper hydraulic pusher pockets** molded cleanly into the `3.75 m` tank wall (`r <= R = 1.875 m`, **ZERO external protruding upper tank brackets**, matching `kinematics_spec.md` §2.5!). Enlarge pocket width, floor depth, and chamfered lower sill proportionally so the beefier `Ø 320–340 mm` barrel has `>= 30 mm` clearance from the lower sill at `100%` Deployed and retracts cleanly inside the pocket at `0%` Stowed (keep matching `3x/4x/6x` pocketed tank & collar shells).
  - Maintain positive stage overlap (`>= 120 mm` at `100%`), bottom-out cushion (`>= 10 mm` at `0%`), zero stow inversion, and validated non-overlapping `1x/3x/4x/5x/7x` `EngineMount` patterns.

---

## 4. Verification & Deliverables (Strictly Inside `mods/OOPS_Parts/alr_v2/alr37/`)
- **Parallel resource guard:** Blender `4.2.9 LTS` with **`-t 3`** (`scene.render.threads_mode = 'FIXED'; scene.render.threads = 3`), Cycles CPU + `OPENIMAGEDENOISE` + `AgX`, lean samples (`32–40` stills, `16–20` GIF), `/usr/bin/ffmpeg` with `:expansion=none` on every `drawtext`. Never touch live `GameData/`, `saves/`, `.craft`, `git`, or sibling leg folders.
- Run `.venv/bin/python mods/OOPS_Parts/alr_v2/alr37/test_kinematics.py` (`0` errors) + Blender mesh intersection / coplanar overlap audit (`0` intersections, `0` coplanar overlaps).
- Re-render and visually self-inspect via `Read` (comparing directly against `alr37_deployed.jpg` and `alr37_stowed_8ribbed.jpg`!) before finishing:
  - `mods/OOPS_Parts/alr_v2/alr37/out/phase1_overview.png`
  - `mods/OOPS_Parts/alr_v2/alr37/out/phase1_closeups.png`
  - `mods/OOPS_Parts/alr_v2/alr37/out/phase1_anim.gif`
- Report updated dimensions, clearances, and triangle counts concisely.
