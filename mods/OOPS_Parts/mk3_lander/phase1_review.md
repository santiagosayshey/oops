# Phase 1 Modular 5-Zone 3D Blockout Review — Pure `Mk3 Lander Can` (`3.75 m × 1.96 m`, 3 Crew)

Open in VS Code Markdown preview (`Ctrl+Shift+V`) to inspect all 3 high-detail Blender `4.2.9 LTS` Phase 1 sheets (12 exterior, macro, real-prop IVA, Easter-egg & section views) plus the `0% -> 100%` deploy animation GIF before Phase 2 PBR texture & baking look-dev.

## Pure `3.75 m` Flat-Top Squat Lander Architecture (`zones/` + `40` Real Installed KSP `.mu` Props)

| Zone Module | Scope & Highlight Geometry | Verification |
|---|---|---|
| `zones/outer_shell.py` | Pure `3.75 m × 1.96 m` (`H/D = 0.523`) smooth flat-top Lander barrel (clean neutral genuinely matte ReStock White, `roughness = 0.78`, `specular = 0.19`, restrained structural seams & lower accent band), stepped `3.75 m` bolted base collar, and **hull-conforming ReStock/Nertea 3+2 cockpit windows** (`+14 mm` slim beveled dark-gunmetal cast bezels, `22 mm` shallow curved glass inset, **zero indented pocket / zero protruding chin shelf**) | `0` Rover refs · `0` inward dent · `Rmax = 1.875 m` (bezels `+14 mm`) |
| `zones/side_lockers.py` | Twin CNC `4×6` X-braced orthogrid `ModuleCargoBay` lockers (`1.20 × 1.12 × 0.47 m`, `1.26 m³`), 360° EPDM seal, 14-hole perforated shelf, L-tracks, harnesses + junction blocks, 3 edge DIN boxes, clean matte ReStock White curved bi-fold doors (`0°..108°`) & 8 hero-visible stays | `43,424` polys · `4/4` direct stay LOS · `0` shelf conduit hits · `<= 0.00025 mm` drift |
| `zones/aft_patio.py` | Recessed rounded-rect `FreeIva`/EVA aft hatch (`0.84 × 1.00 m`, single 6-bolt viewport, recessed 4-spoked rotary wheel + crank, caution stripes, left hinges), knurled yellow grab rails, level `0°..90°` grated patio (`11×14` muted sawtooth boot-scraper, `0.44 m` reach), 2 stays & 3 lower ladder rungs | `+11.0 mm` inward IVA margin · `+59.3 mm` stowed OML margin · `0.0000 mm` drift |
| `zones/roof_and_rcs.py` | Clean ReStock-density flush corner quad RCS (`4` corners × `4` smooth `30°`-splayed De Laval titanium bells, `RCS / Clean` B9 toggle), broad `3.75 m` flat roof deck w/ 4 cardinal ribs + `2.50 m` stepped top hatch collar, flush hull-conforming `6×6` chin LEDs / `5×5` wire guards (`±25°`, `Z = -0.642 m`) & 4-port umbilical | `0` pit moat · De Laval exits `>= 1.884 m` · `Z_top = +0.980 m` |
| `zones/iva_cabin.py` | Ribbed `45°` diamond-quilted 3-seat IVA (`+18 cm` stepped Sci/Eng, elevated eye heights & sleek glare-shield aligned 1:1 with all 5 hull-conforming Lander windows), **`40` real installed KSP `.mu` props** (`NearFutureProps`, `HabTechProps`, `FreeIva`, `JSI`, `Squad` -> `out/iva_props_manifest.json`), Port 2-bay suit locker, Starboard `Snacks 300/300` + `Soil` + tools + sample drawer, & all **8 sculpted 3D OOPS Easter eggs** | `40/40` `.mu` props · `+21.7° / -32.0°` Pilot FOV · `0` shell violations |

## Verified Parametric Dimensions & Kinematics (`1,594 / 1,594` assertions passing)

| Metric / Mechanism | Verified Value | Constraint / Margin |
|---|---|---|
| **Squat Lander Envelope** | `3.750 m` OD × `1.960 m` H (`H/D = 0.523`) | Flush `3.75 m` base (`-0.980 m`) & `2.50 m` / `3.75 m` flat roof (`+0.980 m`) |
| **Hull-Conforming 3+2 Windows** | `R = 1.875 m` (`+14 mm` bezel / `22 mm` glass inset) | Pilot FOV `+21.7°` up / `-32.0°` down · `0 mm` inward dent · `1:1` IVA alignment |
| **Side Lockers & 8× Gas Stays (`0°..108°`)** | Min rod eng `36.7%` · Reserve `+25.0 mm` | `0.0000 mm` pin drift · Min RCS clearance `+373.4 mm` |
| **Aft EVA Patio & 2× Stays (`0°..90°`)** | Min rod eng `41.8%` · Reserve `+53.7 mm` | `0.0000 mm` pin drift · Stowed OML margin `+76.8 mm` · `0.44 m` reach |

---

## 1. Full `0% -> 100%` Deploy Animation (Side Lockers `0°..108°` & EVA Patio `0°..90°`)

![Mk3 Lander Can Deploy Animation](renders/p1_04_deploy_anim.gif)

---

## 2. Pure `3.75 m × 1.96 m` Flat-Top Lander Overview, Side Profile Stack Fit, Aft Open & Roof Deck (`Clean` B9)

![Mk3 Lander Can Overview](renders/p1_01_lander_overview.png)

---

## 3. Micro-Hardware Macros — Hull-Conforming Windows & Flush Chin LEDs, Side Locker, EVA Patio & ReStock Quad RCS

![Mk3 Lander Can Micro-Hardware Macros](renders/p1_02_microhardware_macro.png)

---

## 4. Unified 3-Seat IVA (`40` Real KSP `.mu` Props), All 8 OOPS Easter Eggs & Top-Down Section (`Z = +0.36 m`)

![Mk3 Lander Can Unified IVA and Section](renders/p1_03_iva_and_eggs.png)
