# Phase 1 Surgical Footpad Fix (Fix Pass 3) — ALR-37 'Intrepid' (`3.75 m`, `oops-alr-375`)

Operator reviewed Revision 3 and gave clear, decisive direction:
> *"not approved, and the feet are even more wrong now lol. they should have basically a slightly improved version of the feet from the 25. the rest is good though"*

**This is a SURGICAL footpad + ankle-only pass.** Everything else from Revision 3 is **APPROVED — KEEP 100% UNCHANGED!**

---

## 0. Mandatory First Step (Inspect ALR-25 Reference)
Before editing any file, call `Read` on BOTH of these ALR-25 references (read-only — never modify `alr25/`!):
1. `/home/schau/code/ksp/mods/OOPS_Parts/alr_v2/alr25/footpad.py`
2. `/home/schau/code/ksp/mods/OOPS_Parts/alr_v2/alr25/out/phase2_closeups.png`

---

## 1. KEEP 100% UNCHANGED (Operator Approved!)
Do **NOT** alter the approved Revision 3 proportions or architecture of:
- **Integrated `3.75 m` aft tank & heavy ribbed wrap-collar** (`D = 3.750 m`, `H_TANK = 3.450 m`, `3x/4x/6x` matching pocketed shells, validated `1x/3x/4x/5x/7x` `EngineMount` plate),
- **Chunky monolithic Concept D box-beams** (`640 × 480 mm` root -> `440 × 330 mm` rounded white tip, 2 deep trapezoidal recessed side web pockets, heavy riveted matte-charcoal thermal spine — only adapt the distal ankle-pin tongue/slot cleanly to mate directly with the new skid-shoe's twin clevis ears!),
- **Wider, lower-slung `52°` A-frame stance** (`L_LEG ≈ 2.75 m`, crisp `~280–340 mm` ground clearance beneath the `1.60 m` `5× Vector` booster engine cluster),
- **Beefier stepped two-stage central hydraulic pusher** (`Ø 320 / 364 / 248 / 176 mm`, clamped hydraulic hard-line) and **enlarged flush recessed upper tank wall pockets** (`r <= R = 1.875 m`, zero protruding external upper wall brackets, `>= 30 mm` deployed lower-sill clearance).

---

## 2. DELETE Swing-Link Transfer & REPLACE `footpad.py` + Ankle with Scaled-Up, Upgraded `ALR-25` Skid-Shoe

### A. Delete Rev 3 Ankle Contraption Completely
- **Remove** the twin dark swing links, the lift-off/back-seat transfer motion, the separate floating pedestal, and the 4-ring conical bellows completely.
- Replace with **ONE clean, direct single-pin heavy clevis ankle joint** (only ONE animated `Footpad` transform directly parented/hinged on the ankle pin at the leg tip — zero intermediate links, zero multi-stage transfers!).

### B. Build the Scaled-Up, Slightly Improved `3.75 m` Heavy-Booster Skid-Shoe (`footpad.py`)
Model directly from `alr25/footpad.py` and `alr25/out/phase2_closeups.png`, scaled up cleanly (`~1.45×`) for `3.75 m` heavy-booster duty and upgraded with bolder heavy-lift structural detail:
- **Silhouette & Proportions (Unpainted `Slate Gunmetal` + matte dark charcoal sole — zero white paint on the shoe!):**
  - Elongated curved-lip stadium/capsule skid-shoe: **`~1.05–1.12 m` long (radial) × `~0.56–0.62 m` wide (tangential)**, flat central deck transitioning smoothly into **upturned `~16°–20°` toe and heel ski-lips** (matching `ALR-25`'s iconic silhouette).
  - Continuous beefy **chamfered vertical perimeter side cheeks** wrapping the full shoe and rising smoothly into the upturned ski-lips, framing recessed fore and aft inner deck pockets.
- **Heavy-Lift Structural Upgrades (over `ALR-25`):**
  - **Beefier twin parallel vertical gusseted clevis ears** straddling the leg tip's central ankle tongue/knuckle on ONE heavy transverse burnished steel pivot pin with circular outer bearing boss rings and hex cap nuts.
  - Deep recessed triangular lightening windows milled into both fore and aft clevis gusset faces, reinforced by **6 bold lateral transverse stiffening ribs** (3 per side) tying the clevis ears out to the vertical side cheeks + **2 transverse deck cross-ribs** fore and aft of the gusset base + **6–8 vertical hex deck bolts** seated cleanly inside the recessed fore/aft deck pockets.
  - **Heavy-duty dark charcoal rubber waffle-tread sole** bonded cleanly under the entire curved bottom: continuous chamfered rubber backing pad + coarse heavy-lift **3-column × 9-to-10-row rectangular waffle tread lugs** lofted accurately along the upturned toe and heel ski-lip curve.
  - **Clean leg-tip transition (`primary_leg.py`):** Sculpt the rounded white Concept D beam tip cleanly down into a stout central dark `Slate Gunmetal` chamfered ankle tongue/knuckle (with optional tight dark elastomeric wiper rings flanking the pin bore) slotting directly between the footpad's twin clevis ears — crisp, heavy, industrial, zero gaps and zero external U-frame clutter.

### C. Simple, Rock-Solid Single-Pin Ankle Kinematics (`kinematics.py`)
- **Single-axis smooth rotation (`0` weird flips, `0` floating, `0` swing links):**
  - **Deployed (`100%`, leg at `52°` from `-Z`):** Skid-shoe sits dead horizontal (`0°` world angle, sole normal `-Z`, upturned toe/heel ski-lips clear of the ground, `Z_ground ≈ -1.88 to -1.94 m`, giving `~280–340 mm` crisp clearance under the `5× Vector` engine bells).
  - **Stowed (`0%`, leg vertical `0°`):** As the leg folds straight up vertical (`-128°`), the single ankle pin bends smoothly by only **`~38°` relative to the leg** (`-52° -> -90°`, i.e., ONE direct, monotonic **`90°` world rotation** from horizontal to vertical — `~0.9°` per 1% deploy!), laying the skid-shoe **dead vertical parallel to the tank right against the outer tip of the stowed leg**:
    - Twin gusseted clevis ears embrace the leg tip knuckle on the inward side,
    - Curved upturned ski-lips and heavy dark charcoal waffle tread sole face cleanly **outward** away from the tank (identical clean stowage physics to `ALR-25`!),
    - Tight stowed profile (`r_outer_pad` dramatically tighter than Rev 3's `2.68 m`), **`0` hardware below collar (`Z >= +100 mm`)**, **`0` clipping** against tank, leg beam, or pusher across the entire `0%..100%` sweep (`>= 10 mm` clearances everywhere).

---

## 3. Verification & Deliverables (Strictly Inside `mods/OOPS_Parts/alr_v2/alr37/`)
- **Parallel resource guard:** Blender `4.2.9 LTS` with **`-t 3`** (`scene.render.threads_mode = 'FIXED'; scene.render.threads = 3`), Cycles CPU + `OPENIMAGEDENOISE` + `AgX`, lean samples (`32–40` stills, `16–20` GIF), `/usr/bin/ffmpeg` with `:expansion=none` on every `drawtext`. Never touch `alr25/`, live `GameData/`, `saves/`, `.craft`, or `git`.
- Run `.venv/bin/python mods/OOPS_Parts/alr_v2/alr37/test_kinematics.py` (`0` errors) + Blender mesh intersection / coplanar overlap audit (`0` intersections, `0` coplanar overlaps across the sweep).
- Re-render and self-inspect via `Read` before finishing:
  - `mods/OOPS_Parts/alr_v2/alr37/out/phase1_overview.png`
  - `mods/OOPS_Parts/alr_v2/alr37/out/phase1_closeups.png` (update footpad closeups to showcase the new heavy-lift curved-lip skid-shoe Deployed & Stowed!)
  - `mods/OOPS_Parts/alr_v2/alr37/out/phase1_anim.gif`
- Report updated footpad dimensions, stowed radius, clearances, and triangle counts concisely.
