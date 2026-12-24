# Phase 1 Fix Pass — ALR-37 'Intrepid' (`3.75 m`, `oops-alr-375`)

Operator + independent Photo Analyst reviewed your Phase 1 renders (`phase1_overview.png`, `phase1_closeups.png`, `phase1_anim.gif`) against `mods/OOPS_Parts/alr_v2/renders/alr37/alr37_deployed.jpg` and `kinematics_spec.md` §2.5.

**Re-inspect `mods/OOPS_Parts/alr_v2/renders/alr37/alr37_deployed.jpg` via `Read` before editing** — use it as your strict 1:1 visual ground truth for footpad/bellows/beam/pusher proportions (while keeping the §2.5 **flush recessed upper pusher pocket** and **90° outward rigid stowed footpad** rules).

---

## Mandatory Fixes (All P0 / P1 Items)

### 1. [P0] Rework Footpad & 4-Ring Conical Bellows to Match `alr37_deployed.jpg` 1:1 (Eliminate Bare Stem & Pancake Look)
Operator feedback: *"the feet on the 37 are wrong. it should be using the design from the deployed concept image, not stowed."*
Photo Analyst caught exact visual discrepancies to fix:
- **Zero bare exposed ankle stem:** In Phase 1, the small narrow 4-ring bellows stopped `~97 mm` short of the ankle pin, leaving an exposed skinny metal stem beneath an open clevis fork. Make the **symmetrical circular 4-ring conical charcoal rubber ankle bellows** stout, wider, and **full-height**, mating **flush** from the central pedestal straight up into the chunky rounded dark charcoal tip cuff with **ZERO exposed bare stem**!
- **Tighter, chunkier 1:1 ski-plate proportions (no thin oversized octagonal pancake):**
  - Reduce footprint from oversized `1.06 × 0.76 m` to a confident, compact elongated chamfered-corner rectangular (`~1.38–1.40:1`) ski-plate of **`~0.90–0.94 m × 0.65–0.68 m`**, matching `alr37_deployed.jpg`'s scale relative to the `3.75 m` booster.
  - Increase structural tray thickness (`~105–115 mm` total height from sole bottom to rib crests, up from flimsy `85 mm`), with a crisp tall `45°` beveled perimeter rim, **8 distinct bold slender radial gusset ribs** (2 longitudinal, 2 transverse, 4 corner diagonals) radiating cleanly from the sturdy compact central pedestal, and a **chunky matte-charcoal notched rubber sole** (`~28–32 mm` thick with bold aerospace tread blocks/notches rather than tiny razor saw-teeth).
  - Unpainted `Slate Gunmetal` metal + matte charcoal sole/bellows throughout (zero white paint on footpad).
- **Stowed (`0%`) orientation:** Rotate that **exact same rigid 3D footpad mesh** `90°` outward so its **8-ribbed top face faces OUTWARD (`+r`)** and its **thin notched dark sole faces INWARD (`-r`)** parallel to the smooth white upper tank hull (zero morphing, zero tank skin clipping across the full width of the pad!).

### 2. [P0] Tighten Stowed Flushness (Eliminate `390 mm` Radial Bulge) & Smooth Ankle Rotation
- **Pull stowed legs tight to the `3.75 m` tank wall:**
  - Removing the `97 mm` bare exposed stem reduces `H_ANKLE` from `286 mm` down to **`~185–205 mm`** (pedestal + stout full-height 4-ring bellows directly into the rounded tip cuff).
  - Pull `HINGE` radially inward (e.g., `r_hinge ≈ 2.00–2.04 m`, down from `2.10 m`), cutting the `390 mm` stowed radial bulge down by `~80–110 mm` (`r_outer_stowed ≈ 2.18–2.22 m` max), closing the huge `85 mm` beam-to-tank air gap and `119 mm` deck-to-leg-tip void down to tight, believable mechanical clearances (`~15–35 mm`, still `>= 10 mm` everywhere in `test_kinematics.py`!).
  - Validate 3D clearance of the full width of the flat stowed footpad (`±PAD_WID/2`) against the curved `R = 1.875 m` tank wall AND against the tapered leg tip cuff so there is zero clipping at ANY azimuth or edge.
- **Clean up mid-transit ankle motion (`phase1_anim.gif`):**
  - Keep the ankle rotation smooth and well-paced across the sweep (`0% -> 100%`) rather than holding rigid until `70%` and whipping violently at `50%..21%`. Start ankle transition earlier (e.g. smooth over `t ∈ [0.08, 0.85]` with level hold on `0.85..1.00`, or monotonic smooth interpolation with gentle ease) so the footpad never snaps abruptly or looks broken mid-flight, while staying 100% collision-free (`0` leg-through-sole, `0` tank clipping, `0` bellows pinch).

### 3. [P1] Bulk Up Box-Beams & Stepped Two-Stage Pusher + Trim Excessive Lanky Reach
Operator global feedback: *"Legs overall feel slightly too thin/long because Claude sized for worst-case giant engines; be slightly more aggressive on clearance and noticeably chunkier/bulkier."*
- **Shorten & plant stance (more aggressive clearance over 5-engine booster cluster):**
  - Trim leg length by **~12–15%** from lanky `3.25 m` down to **`~2.78–2.90 m`** (planted `~45°–48°` stance from `-Z`), targeting **`~320–420 mm`** crisp ground clearance beneath the `1.60 m`-long `5× Vector` engine cluster (`Z_ground ≈ -1.92 to -2.02 m`, instead of overly tall `623 mm` stilts).
  - Proportionally tune integrated aft tank height (`H_tank ≈ 3.30–3.45 m`, `~0.88–0.92 D`) and heavy ribbed wrap-collar height (`~0.85–0.90 m`) to match `alr37_deployed.jpg`'s stout heavy-booster proportions.
- **Noticeably chunkier monolithic Concept D box-beams:**
  - Thicken cross-section decisively: root tangential width **`W_ROOT ≈ 0.48–0.52 m`** tapering to **`W_TIP ≈ 0.27–0.30 m`** rounded dark tip clevis; root radial depth **`ROOT_DEPTH ≈ 0.36–0.40 m`** tapering to **`TIP_DEPTH ≈ 0.20–0.22 m`**.
  - Beefier beveled ceramic-white outer truss rails framing 3 crisp deep recessed trapezoidal side web pockets with bold diagonal ribs, solid tapered matte-charcoal riveted thermal lower spine plate, and chunky dark charcoal tip cuff.
- **Noticeably chunkier stepped two-stage central hydraulic pusher (no pencil-thin struts):**
  - Scale up hydraulic diameters ~35–45%: outer barrel **`Ø 225–245 mm`** (`BARREL_R ≈ 0.112–0.122 m`, prominent stepped gland collars `~Ø 260–280 mm`), mid-stage cylinder **`Ø 175–190 mm`**, inner satin rod **`Ø 125–140 mm`**, plus beefier clamped dark hydraulic hard-line.
  - Keep positive stage overlap (`>= 120 mm` at `100%`), bottom-out cushion (`>= 10 mm` at `0%`), and zero stow inversion.

### 4. [P1] Flush Recessed Upper Pocket Lower-Sill Clearance (Keep Flush — ZERO Protruding Brackets!)
- **KEEP the flush recessed vertical upper hydraulic pusher pockets** molded into the tank wall (`r <= R = 1.875 m`, **ZERO protruding external wall brackets**, matching `kinematics_spec.md` §2.5).
- Photo Analyst flagged that at `100%` Deployed, the back of the extended pusher barrel visually grazed the white lower sill of the vertical pocket (`~0 mm` visual gap).
- Widen the pocket cleanly for the beefier barrel (`POCKET_HALF_W` generous clearance), deepen `R_POCKET_FLOOR` as needed so the stowed pusher + box-beam tuck flush, and **extend/chamfer the lower sill of the vertical pocket downward** so the deployed `100%` pusher barrel has **>= 30 mm clean visible clearance** from the lower sill (assert this explicitly in `test_kinematics.py`!).

### 5. [P2] Clean Contact Sheet Typography & Lean Tessellation
- Fix the choppy double-outline text ghosting on `out/phase1_overview.png` panel labels (match the clean typography in `out/phase1_closeups.png` and keep `:expansion=none` on all `ffmpeg` `drawtext` filters so `%` renders cleanly).
- While updating geometry, trim excessive revolve/bevel segment counts (`144 -> 64`, `48 -> 32`, `32 -> 24`) toward the Phase 3 budget (`<= 16k` active tris total for 4 legs) — this also speeds up Blender `-t 3` rendering while keeping clean silhouettes.

---

## Verification & Deliverables (Strictly Inside `mods/OOPS_Parts/alr_v2/alr37/`)
- Remember: **Blender `4.2.9 LTS` with `-t 3`** (`scene.render.threads_mode = 'FIXED'; scene.render.threads = 3`), Cycles CPU + `OPENIMAGEDENOISE` + `AgX`, lean samples (`32–40` stills, `16–20` GIF). Never touch live `GameData/`, `saves/`, `.craft`, `git`, or any sibling leg folder.
- Run `.venv/bin/python mods/OOPS_Parts/alr_v2/alr37/test_kinematics.py` (`0` errors, including explicit lower-pocket-sill clearance and 3D stowed footpad-width vs curved tank clearance).
- Re-render and visually inspect via `Read` before finishing:
  - `mods/OOPS_Parts/alr_v2/alr37/out/phase1_overview.png`
  - `mods/OOPS_Parts/alr_v2/alr37/out/phase1_closeups.png`
  - `mods/OOPS_Parts/alr_v2/alr37/out/phase1_anim.gif`
- Report updated dimensions, clearances, and per-leg triangle count concisely.
