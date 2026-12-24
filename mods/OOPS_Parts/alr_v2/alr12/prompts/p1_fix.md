# Phase 1 Targeted Fix Pass — ALR-12 'Viking' (`alr12`)

Independent Photo Analyst audit of `phase1_overview.png`, `phase1_closeups.png`, and `phase1_anim.gif` passed your kinematics (`52/52`), paired wishbones, 5-pleat dust boot, zero stowed overhang, and outward `90°` stowed 8-spoke footpad — and returned **FAIL** on **two specific visual/mechanical defects** vs `alr12_deployed.jpg`. Fix BOTH cleanly in one focused pass, re-verify `test_kinematics.py`, re-render all 3 deliverables, and inspect them via `Read`.

## Fix 1 — Re-Route Braided Hydraulic Hose (Collar-to-Barrel Dynamic Flex U-Loop)
**Observed defect:** Currently the hose anchors to an off-center boss on the **4-bolt upper wall clevis plate**, pulls almost straight/grazing the upper barrel taper when Deployed, and flips onto the outer side of the barrel in Stowed with an outward bow and a sharp ~90° horizontal L-kink across the lower-right face of the 4-bolt plate.

**Required fix (faithful to `alr12_deployed.jpg` + `.mu`-safe rigid-transform animation):**
1. **Remove the hose boss/fitting from the 4-bolt upper wall clevis plate** (keep that plate crisp and clean with its 4 bolts and twin tapered clevis ears).
2. **Anchor the lower/fixed end of the hose to an angled steel hex crimp fitting mounted in the ribbed wrap-collar** (or on the lower collar lug block / rimless saddle pad so it stays parented under each leg root for `3/4/6` switching, e.g. near `z ≈ 0.04–0.06 m`, `y ≈ +0.055–0.070 m` inside the unobstructed flank corridor between the upper clevis ear and the `+Y` wishbone).
3. **Anchor the moving end of the hose to an angled steel hex crimp fitting on the rear/underside-flank of the shock barrel** (`local +X` underside quadrant when deployed, slight `+Y` offset, below the light-grey mid-band and above the wishbone clamp collar, keeping the outer/front `-X` barrel face 100% clean).
4. **Animate as a smooth constant-arc-length segmented rigid chain** (`6–8` short smooth braided segments with overlapping rounded cuff/sleeve ends driven by a pure-Python constant-arc-length cubic Bezier/spline solver in `kinematics.py` — 100% compatible with KSP `.mu` rigid Transform curves, zero skinning):
   - **Deployed (`50%..100%`):** Forms a natural, graceful **curved slack U-loop** sweeping cleanly behind the underside/inner flank from the wrap-collar fitting to the rear barrel port (matching `alr12_deployed.jpg`, zero taut grazing against the barrel).
   - **Stowed (`0%`):** Extends smoothly upward along the inner/side flank corridor between collar and barrel port — **tucked cleanly within the barrel radial silhouette** (zero outward bow past the barrel edge, zero sharp ~90° L-kink, `>= 2.0 mm` verified clearance to tank, upper clevis plate/ears, barrel, and wishbones across all `101` samples in `test_kinematics.py`).

## Fix 2 — Rebalance Leg Proportions Toward `alr12_deployed.jpg` (Chunkier, Less Spindly)
**Observed defect:** Legs currently read noticeably longer and spindlier than `alr12_deployed.jpg` — exposed lower titanium shaft (`~485 mm`) is much longer than the 5-pleat boot (`330 mm`), upper barrel reads slim relative to total length, and the `260 mm` footpads look undersized (`~0.4×` Terrier nozzle diameter).

**Required fix (keep ReStock-chunky silhouette + full clearances):**
1. **Shorten total deployed leg length & exposed lower shaft** so the exposed titanium lower shaft below the 5-pleat dust boot is **shorter than the boot** (`~0.20–0.26 m` exposed shaft vs `~0.28–0.31 m` extended 5-pleat boot, matching `alr12_deployed.jpg`!), targeting `LEG_LEN_DEPLOYED ≈ 1.60–1.66 m` (with `BARREL_W1 ≈ 0.98–1.04 m`, `HINGE_Z ≈ 0.24–0.26 m`):
   - Maintain clear `LV-909 Terrier` (`0.83 m`) nozzle clearance at Nominal (`75% / 45°`, **`>= 140 mm` exit gap**) and generous clearance at Steep (`50% / 30°`, **`>= 380 mm` exit gap**, `~1.25–1.35 m` vertical reach below `Z = 0`).
2. **Beef up barrel, boot, shaft, and 8-spoke footpad proportions slightly** while staying true to the `ALR-12` spec:
   - Shock barrel diameter **`~102–106 mm`** (`BARREL_R = 0.051–0.053 m`), dust boot outer radius `~63–65 mm`, titanium shaft **`~56–58 mm`** (`SHAFT_R = 0.028–0.029 m`).
   - 8-spoke circular dish footpad diameter **`~285–300 mm`** (`PAD_R = 0.142–0.150 m`) with chunky beveled outer rim and bold 8 radial spokes so the pad reads solidly planted against the `1.25 m` tank and Terrier bell.
   - Re-verify ALL `test_kinematics.py` checks (`0` collisions, `>= 2.0 mm` clearances everywhere including `>= 8 mm` footpad-vs-shaft and `>= 15 mm` footpad-vs-tank stowed, wishbone `>= 30 mm` overlap / `>= 5 mm` bottom-out, shaft `>= 100 mm` overlap, `0` overhang below `Z = -0.045 m`, `3/4/6` neighbor clearances, AND constant-arc-length hose tolerances + clearances).

## Execution & Verification Rules
- Keep Blender invoked with **`-t 3`** (`threads_mode = 'FIXED'`, `threads = 3`), Cycles CPU + `OPENIMAGEDENOISE` + `AgX`, lean samples.
- Run `.venv/bin/python mods/OOPS_Parts/alr_v2/alr12/test_kinematics.py` first (`0` errors).
- Re-render `out/phase1_overview.png`, `out/phase1_closeups.png`, and `out/phase1_anim.gif` (make sure the GIF holds clearly for ~4–5 frames at Stowed `0%` as well as Deployed Nominal `75%`!).
- Inspect `out/phase1_overview.png` and `out/phase1_closeups.png` via `Read` before finishing to confirm BOTH fixes are visibly resolved.
- Stay strictly inside `mods/OOPS_Parts/alr_v2/alr12/`. Never touch live `GameData/`, `saves/`, `.craft`, or git.
