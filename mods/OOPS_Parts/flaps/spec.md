# OOPS Aerospace — Starship Forward & Aft Aero Flaps (`AF` Series)
## Engineering Design & Visual Specification (Phase 0)

**Target Mod Folder:** `GameData/OOPS_Parts/Parts/flaps/` (`[Mod: OOPS Aerospace]`, `VABOrganizer`: `Aero -> deployableControlSurfaces`, `0` `Misc`)  
**Naming Heritage:** Apex Stooping Raptors — high-speed skydiving birds that fold their wings inward in a vertical stoop and flare right before touchdown (`AF-37 'Kestrel'` `3.75 m`, `AF-50 'Peregrine'` `5.0 m` Hero, `AF-75 'Condor'` `7.5 m`)  
**Inspiration:** SpaceX Starship Block 2 inward-folding skydiver drag-control flaps + sculpted cylindrical hull hinge shrouds, matched 1:1 in materials, finishes (`5` `B9PartSwitch` variants), `24 cm` hexagonal ceramic TPS gauge, and CNC titanium piano-hinge craftsmanship to OOPS `RHF` Reusable Hinged Fairings and `ReStock`.

---

## 1. Visual Concept Library

Open in Markdown preview (`Ctrl+Shift+V` in VS Code) to inspect all 4 engineering sheets inline.

| # | Sheet | Focus |
|---|---|---|
| 1 | [concept_01_planforms_and_ssto.jpg](renders/concept_01_planforms_and_ssto.jpg) | Full `5.0 m` reusable SSTO flight regimes (`Ascent 0°`, `Skydiver Belly-Flop 45°–85°`, `Flip-and-Burn` propulsive KSC return) & Aft/Forward planform balance |
| 2 | [concept_02_hinge_shroud_cutaway.jpg](renders/concept_02_hinge_shroud_cutaway.jpg) | Sculpted `5.0 m` cylindrical hull hinge shroud, windward TPS thermal cheek lip + labyrinth seal, dorsal CNC `Ti-6Al-4V` cutaway, and `0°->45°->85°` axial kinematics |
| 3 | [concept_03_five_finishes.jpg](renders/concept_03_five_finishes.jpg) | Complete `5`-finish `B9PartSwitch` matrix matched 1:1 to `RHF` (Windward top row + Dorsal bottom row) |
| 4 | [concept_04_three_size_family.jpg](renders/concept_04_three_size_family.jpg) | True-scale `3`-size parametric family (`3.75 m` `Kestrel`, `5.0 m` `Peregrine` Hero, `7.5 m` `Condor`) at constant `24 cm` hex tile pitch + chiral Port/Starboard pair layout |

![5.0m Reusable SSTO Flight Regimes and Planform Balance](renders/concept_01_planforms_and_ssto.jpg)
*Concept caveat (`concept_01`): Panels 1–3 show the overall flight states and `~1.9×` Aft-to-Forward planform balance clearly, though the illustrator rendered windward flap undersides in satin metal instead of dark hex TPS and projected Panel 1 folded flaps slightly sideways. Phase 1 Blender geometry follows `concept_02` (full dark hex TPS on windward flap faces, flaps tucked cleanly parallel to the dorsal flanks at `0°`).*

![Sculpted Cylindrical Hull Hinge Shroud and Inward-Folding Kinematics Cutaway](renders/concept_02_hinge_shroud_cutaway.jpg)
*Concept caveat (`concept_02`): Panel A's lower-right leader arrow points toward the outer flap tip rather than the curved shroud cheek lip at the root; the mechanical layout itself (windward TPS cheek lip + labyrinth seal, dorsal multi-knuckle `Ti-6Al-4V` hinge + leeward push-rod actuators, and Panel C's `0°->45°->85°` hull-clear swing arc) is the exact Phase 1 CAD reference.*

![Five RHF-Matched B9PartSwitch Finishes Matrix](renders/concept_03_five_finishes.jpg)
*Concept caveat (`concept_03`): Swatch reference for the 5 finish palettes, charcoal pinstripe bands, and windward/dorsal TPS splits; ignore the illustrative bullet fairing overlaid on the blade face and follow `concept_02` for true hull-mounted shroud geometry.*

![Parametric Three-Size Family Progression and Chiral L/R Pair Architecture](renders/concept_04_three_size_family.jpg)

---

## 2. Core Mechanical, Shroud & `ModuleAeroSurface` Architecture

### 2.1 Sculpted Cylindrical Hull Hinge Shroud (`R = D/2` Saddle Conformity)
- **Zero-Gap Hull Saddle:** The stationary shroud base (`HingeShroud_Base`) is sculpted with an exact cylindrical inner saddle radius `R = D/2` (`2.50 m` on `AF-50`, `1.875 m` on `AF-37`, `3.75 m` on `AF-75`) wrapping `~24°` around the tank circumference, blended into feathered teardrop upper and lower aerodynamic runout cones (`+0.50 m` to `+0.60 m` fore/aft taper) so the assembly merges organically into `5.0 m` / `3.75 m` / `7.5 m` hulls with zero boxy ledges.
- **Windward Thermal Cheek Lip & Labyrinth Seal (`-Z` side):** A curved ceramic-TPS-clad cheek fairing extends seamlessly from the tank surface out over the rounded RCC hinge barrel (`R_hinge`), terminating in a stepped dark braided graphite/Inconel labyrinth rope seal. Whether the flap is tucked at `0°` or spread broadside at `85°`, hypersonic windward plasma sees a continuous curved thermal lip with zero direct line-of-sight into the hinge bay.
- **Sleek Organically Rounded Teardrop Dome & Dorsal Hinge Collar (`+Y` side):** Instead of an exposed open actuator trench, the smooth rounded aerodynamic teardrop fairing dome tapers continuously into a rounded fore ogive nose cone and slender aft teardrop tail cone (both narrowing into a true elliptical teardrop footprint on the `R = D/2` cylinder with `C1`-tangent concave fillet skirts). Along the blade root span, the dorsal dome curls tightly into a low-profile concentric rotary collar framing recessed CNC-forged `Ti-6Al-4V` interlocking multi-knuckle piano hinge stations (`3`–`8` blade knuckles scaling with diameter), a continuous dark `MoS2`-lubricated steel hinge pin with flush bulkhead end-caps, and contoured flush-bolted service access panels over the sealed internal rotary drive — **zero external push-rod arms, clevises, or exposed hydraulic linkages**.
- **Compatibility with `RHF-50 'Deinosuchus'`:** Because `RHF-50` deploys `3` moving lotus petals above `node_stack_bottom`, Forward Flaps mount cleanly on the stationary upper `5.0 m` cylindrical hull (`NR-6400`, `N-Series Service Bay`, `NCR-1`/`NCR-2`, or fixed upper barrel) directly below the `RHF-50` base collar — never onto moving fairing petals. The feathered conical upper shroud runout also allows optional `~10°–14°` VAB pitch canting onto fixed `5.0 m` nosecones (`NR-C-12800` / `Mk16A`) without exposed corners.

### 2.2 Inward-Folding Kinematics & Zero-Collision Proof (`0°`–`85°`)
- **Pure Stock `ModuleAeroSurface` Rotation (Zero Custom C# or External Linkages):** Every flap rotates cleanly around its longitudinal hinge axis (`FlapPivot`) driven directly by stock `ModuleAeroSurface` — sealed internal rotary drive ("black magic" internal actuation inside the teardrop dome, zero `FXModuleLookAtConstraint` push-rod arms).
- **Longitudinal Hinge Axis:** Unlike transverse aircraft elevons or stock airbrakes, the hinge axis runs **longitudinally (parallel to rocket `+Y`)** at radial offset `R_pivot = R_hull + Δr` (`Δr = 0.24 m` on `AF-50A`, `0.20 m` on `AF-50F`), seated snugly inside the rounded teardrop hinge shroud.
- **Closed-Form Hull & Fairing Clearance:** Measuring fold angle from flat broadside (`-5°` at `85°` deploy) back to folded dorsal (`+80°` at `0°` retracted), every point on the asymmetric airfoil blade stays strictly outside the `R = D/2` hull cylinder (`>= 105 mm` on `AF-50`), clears the concentric windward ceramic cheek lip by `>= 12 mm`, and clears the rounded dorsal fairing shoulder by `>= 30 mm` across the entire `0°..95°` sweep.
- **Recommended `ModuleAeroSurface` Rest vs. Deploy Convention (Sign-Off Gate Item #1):**
  - **`0°` Retracted (`Brakes OFF` / Default Launch & Landing State):** Flap folded **inward/dorsally** (`85°` back from the belly plane, parallel to the dorsal flanks). Presents a sleek, compact pad/VAB/ascent silhouette and keeps flaps tucked clear during vertical terminal touchdown.
  - **`45°` Mid-Deploy (`Deploy ON`, `Authority Limiter ~53%`):** Classic Starship V-dihedral skydiver cruise trim, giving symmetric bidirectional control deflection (`0°` tucked <-> `85°` flat) around trim.
  - **`85°` Full Deploy (`Brakes ON`, `Authority Limiter 100%`):** Flap spread **fully flat broadside** (`180°` coplanar with the TPS belly) for peak skydiver braking drag (`Cd = 2.4`) and maximum forward nose-up torque during the terminal flip-and-burn (when Aft flaps fold back to `0°` while Forward flaps stay at `85°`).
  - *Why this convention fits KSP natively:* Pressing **Brakes (`B`)** or setting `vessel.control.brakes = True` in kRPC spreads the flaps into high-drag braking posture, and KSP's `ModuleAeroSurface` `SpeedBrake` curve computes minimum drag at `0°` retracted and maximum `sin(AoA)` drag at `+85°` deployed.

### 2.3 Pure Stock `ModuleAeroSurface` Aerodynamics & Thermal Design
- **Pure Stock Module First (`Trajectories`, MechJeb, SAS & kRPC `0.8.0` Native):**
  - `name = ModuleAeroSurface` | `useInternalDragModel = True` | `transformName = FlapPivot`
  - `liftingSurfaceCurve = SpeedBrake`: Zero lift at all angles of attack (`Cl = 0`), monotonic drag rising smoothly from `Cd = 0.01` (edge-on) to `Cd = 2.40` (broadside `90°`). This eliminates the classic KSP canard nose-lift flip instability during vertical ascent while delivering predictable, stall-free skydiver drag torque during belly-flop descent. Hypersonic crossrange body lift (`L/D ~ 0.3–0.5` at `60°–70°` angle of attack) comes naturally from the `5.0 m` cylindrical hull (`BodyLift` curve).
  - `ctrlSurfaceRange = 85` | `ctrlRangeFactor = 0.50` (`±42.5°` dynamic control travel around trim) | `ctrlSurfaceArea = 1.0` | `actuatorSpeed = 35` | `defaultActionGroup = Brakes`
  - `ignorePitch = false` | `ignoreYaw = false` (control authority active out of the box; Phase 3 live flight test verifies stock `ModuleAeroSurface` pitch/roll/yaw axis behavior on horizontal belly-flop and determines whether an optional thin `OOPS_Parts.dll` helper is needed solely if stock `ModuleAeroSurface` suppresses Roll input).
  - **Reentry Thermal Rating (No `uncasedTemp` Explosion Trap):** Stock `airbrake1` sets `uncasedTemp = 1200 K`, causing immediate overheat if deployed at Mach 6. Because the windward face of every flap is a full ceramic TPS heatshield, all `AF` flaps set **`maxTemp = 2700`**, **`skinMaxTemp = 2900`**, **`casedTemp = 2900`**, and **`uncasedTemp = 2900`** — matching `RHF` reusable orbital & Duna/Kerbin atmospheric entry ratings.

### 2.4 Chiral Port (`L`) & Starboard (`R`) Pair Architecture (Sign-Off Gate Item #2)
- **Geometric Proof of Chirality:** Each flap is simultaneously asymmetric in 3 axes: swept upper leading edge (`+Y`), bi-facial cladding (black hex TPS on windward `-Z`, brushed stainless/white on dorsal `+Z`), and unidirectional dorsal fold (`+Z`). Because KSP VAB/SPH `2×` Mirror Symmetry rotates the twin `180°` around local `Y` rather than mirroring mesh geometry, mirroring a single chiral part flips its black TPS belly onto the dorsal back and reverses its fold direction into the windward plasma.
- **Recommended Solution — Dedicated Port (`L`) & Starboard (`R`) Parts (`4` parts per diameter):**
  - `Forward Flap (Port)` + `Forward Flap (Starboard)` + `Aft Flap (Port)` + `Aft Flap (Starboard)`.
  - Zero custom mirror-hack plugin risk, exact swept Block 2 silhouette, exact TPS windward / stainless dorsal on both flanks, and 100% deterministic `ModuleAeroSurface` deflection polarity. Place Port (`1×`) and Starboard (`1×`) with VAB Angle Snap in under 10 seconds.
  - **Shared Texture Atlas:** All `4` parts of a diameter tier share **one** colocated texture set inside `GameData/OOPS_Parts/Parts/flaps/` (zero duplicate textures or VRAM overhead).

### 2.5 `5.0 m` Reusable Rocket SSTO Trim & Terminal Velocity Sizing
- **Reference `5.0 m` SSTO Vehicle:** `RHF-50 'Deinosuchus'` (`Medium 10.0 m`) + `NR-6400` / `N-Series Service Bay` forward section + `NR-25600` + `NR-12800` main tanks + `NR-L2` engine cluster + landing ring (`~34 m` tall, `~48 t` empty reentry mass with `~600 m/s` landing propellant reserve, empty CoM `~37%` from aft skirt -> `L_aft ~ 10 m`, `L_fwd ~ 16 m`).
- **Natural Skydiver Trim (`A_aft / A_fwd = 1.92`):**
  - `AF-50A` Aft Flap: `12.24 m²` each (`24.48 m²` pair, `deflectionLiftCoeff = 3.50` each using exact stock KSP `3.52 m²` per unit lift area).
  - `AF-50F` Forward Flap: `6.36 m²` each (`12.72 m²` pair, `deflectionLiftCoeff = 1.80` each).
  - Balances empty aft-heavy CoM cleanly near `~50°` trim while leaving ample control margin both when empty and when returning cargo inside `RHF-50`.
- **Kerbin Zero-Parachute Terminal Velocity:** Combined `37.2 m²` deployed flap brake area (`10.6` total `deflectionLiftCoeff`) plus `5 m × 34 m` fuselage crossflow drag yields a sea-level belly-flop terminal speed of **`~70–85 m/s`** on a `48 t` reentry stack, requiring only **`~200–350 m/s` Δv** for the terminal flip and suicide burn onto the KSC pad (and scaling proportionally to `3.75 m` and `7.5 m` SSTOs).
- **Mass Budget:** `4`-flap suite mass on `AF-50` is `3.80 t` (`~7.9%` of `48 t` landing mass, matching real Starship's `~8%` flap mass fraction).

---

## 3. Five `B9PartSwitch` Finishes (Matched 1:1 to OOPS `RHF`)

Single clean `ModuleB9PartSwitch` (`moduleID = finishSwitch`, `switcherDescription = Finish`, `affectDragCubes = false`) swapping `_MainTex` (`RGB` albedo + `Alpha` smoothness for `Deferred`), `_BumpMap` (`3` distinct normal sets so bare-metal and clean-white finishes have zero ghost hex-tile grout lines), and hardware maps (`hw_flight` vs `hw_dark`). Physical hex tile pitch is locked at **`0.24 m` flat-to-flat** across every diameter tier to match `RHF` tile-for-tile.

| Subtype (`name`) | VAB Title | Swatch (`primary` / `secondary`) | Windward Face & Shroud Cheek (`-Z`) | Dorsal Face & Shroud Spine (`+Z`) | Hinge Hardware & Normal Set |
|---|---|---|---|---|---|
| `StarshipTPS` *(default)* | `Starship TPS` | `#a8b2bc` / `#23262b` | `24 cm` matte-charcoal beveled hex ceramic TPS (`Smoothness 25–42`) + staggered honeycomb border + smooth dark-graphite RCC leading edge & cheek lip | Brushed `304L` satin stainless steel (`Smoothness 115–145`) with subtle panel tone spread, flush lap seams & dark metallic service hatches | Brushed medium-grey satin `Ti-6Al-4V` (`hw_flight`) + `half_tps_NRM` |
| `ReStockWhite` | `ReStock White + TPS` | `#dcdedf` / `#25282d` | `24 cm` matte-charcoal beveled hex ceramic TPS + staggered honeycomb border + dark-graphite RCC leading edge & cheek lip | Semi-matte warm off-white ReStock composite (`#E5E6E3`, `Smoothness 50–70`) with dark-charcoal double-pinstripe trim band & metallic hatches | Satin light-grey `Ti-6Al-4V` (`hw_flight`) + `half_tps_NRM` |
| `ReStockClean` | `ReStock White` | `#e4e6e8` / `#555d66` | Full clean ReStock off-white segmented panels + charcoal double-pinstripe trim + matte dark-graphite leading edge cap (zero hex tiles) | Full clean ReStock off-white segmented panels + charcoal double-pinstripe trim & metallic hatches (zero hex tiles) | Satin light-grey `Ti-6Al-4V` (`hw_flight`) + `bare_metal_NRM` |
| `DarkThermal` | `Dark Thermal` | `#23272e` / `#3c434d` | Full `24 cm` matte-charcoal beveled hex ceramic TPS + dark-graphite RCC leading edge | Full `24 cm` matte-charcoal beveled hex ceramic TPS across dorsal blade & shroud | Hard-anodized satin-blackened `Ti-6Al-4V` + DLC black-chrome push-rods (`hw_dark`) + `full_tps_NRM` |
| `BareStainless` | `Bare Stainless` | `#b8c2cc` / `#6c7682` | Full brushed `304L` satin stainless panels with flush lap seams & fastener rows (zero hex tiles) | Full brushed `304L` satin stainless panels with flush hatches & subtle panel sheen variation (zero hex tiles) | Brushed satin `Ti-6Al-4V` (`hw_flight`) + `bare_metal_NRM` |

---

## 4. Parametric 3-Size Family Progression, Part Specs & Balance

Hardware complexity scales authentically by tier (hinge knuckle stations, actuator pod counts, and hull saddle radius `R = D/2` scale parametrically while physical TPS tile pitch stays locked at `24 cm`). All parts assign `category = Aero`, `bulkheadProfiles = srf`, `VABORGANIZER { organizerSubcategory = deployableControlSurfaces }`, `crashTolerance = 14`, `maxTemp = 2700`, `skinMaxTemp = 2900`, `casedTemp = 2900`, `uncasedTemp = 2900`.

| Tier & Heritage | Part IDs (`L` / `R`) | Hull Dia (`R`) | Role | Shroud Len | Root / Tip Chord | Outboard Span | Area (`m²`) | `deflectionLiftCoeff` | Rotary Knuckles (Blade/Shroud) | Mass (ea) | Cost (ea) | CTT Tech Node |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **`AF-37 'Kestrel'`** *(3.75 m Sibling)* | `oops-af-375-fwd-l` / `-r` | `3.75 m` (`1.875 m`) | Forward | `5.07 m` | `3.00 / 1.65 m` | `1.54 m` | `3.57` | `1.02` | `3` / `4` | `0.36 t` | `$1,600` | `exoticAlloys` |
| **`AF-37 'Kestrel'`** *(3.75 m Sibling)* | `oops-af-375-aft-l` / `-r` | `3.75 m` (`1.875 m`) | Aft | `7.25 m` | `4.50 / 2.70 m` | `1.91 m` | `6.89` | `1.96` | `5` / `6` | `0.70 t` | `$2,800` | `exoticAlloys` |
| **`AF-50 'Peregrine'`** *(5.0 m Phase 3 Hero)* | `oops-af-500-fwd-l` / `-r` | `5.00 m` (`2.500 m`) | Forward | `6.76 m` | `4.00 / 2.20 m` | `2.05 m` | `6.36` | `1.80` | `4` / `5` | `0.65 t` | `$2,600` | `aerospaceComposites` |
| **`AF-50 'Peregrine'`** *(5.0 m Phase 3 Hero)* | `oops-af-500-aft-l` / `-r` | `5.00 m` (`2.500 m`) | Aft | `9.66 m` | `6.00 / 3.60 m` | `2.55 m` | `12.24` | `3.50` | `6` / `7` | `1.25 t` | `$4,400` | `aerospaceComposites` |
| **`AF-75 'Condor'`** *(7.5 m Heavy Sibling)* | `oops-af-750-fwd-l` / `-r` | `7.50 m` (`3.750 m`) | Forward | `10.13 m` | `6.00 / 3.30 m` | `3.08 m` | `14.30` | `4.06` | `5` / `6` | `1.45 t` | `$5,200` | `advAerospaceEngineering` |
| **`AF-75 'Condor'`** *(7.5 m Heavy Sibling)* | `oops-af-750-aft-l` / `-r` | `7.50 m` (`3.750 m`) | Aft | `14.50 m` | `9.00 / 5.40 m` | `3.83 m` | `27.54` | `7.82` | `8` / `9` | `2.80 t` | `$8,800` | `advAerospaceEngineering` |

**Part Descriptions (VAB Flavor):**
- **`AF-37 'Kestrel'` (`3.75 m`):** *"Named for the hovering falcon that parks itself in a headwind without breaking a sweat, the Kestrel pair turns a 3.75 m reusable stage into a steerable ceramic skydiver. Sculpted cylindrical hinge shrouds keep hypersonic plasma off the titanium knuckles while letting you leave the parachutes in the VAB."*
- **`AF-50 'Peregrine'` (`5.0 m` Hero):** *"Inspired by the fastest stooping diver on Earth, the Peregrine flap suite lets a 5.0 m rocket SSTO plummet broadside through reentry plasma, steer down to the KSC coast on pure differential drag, and snap its aft flaps inward to whip vertical for a propulsive landing. Parachutes void the warranty."*
- **`AF-75 'Condor'` (`7.5 m`):** *"When your returning spacecraft weighs as much as a regional airliner, 'just add more drogues' stops being funny. Built with eight forged titanium rotary hinge stations tucked inside a streamlined ceramic teardrop shroud, the Condor suite gives 7.5 m super-heavy Starliners the braking surface of a small barn door with significantly better heat resistance."*

---

## 5. KSP Packaging, Atlas Layout & Phased Execution Plan

- **Colocated `GameData/OOPS_Parts/Parts/flaps/` Packaging:**
  - Per diameter tier (`af37`, `af50`, `af75`): `4` `.mu` + `.cfg` files (`fwd-l`, `fwd-r`, `aft-l`, `aft-r`) sharing **1** colocated `2048×2048` blade/shroud texture set (`5` `_DIFF.png` + `3` `_NRM.png`) and **1** `1024×1024` hardware atlas (`hw_flight_DIFF.png`, `hw_dark_DIFF.png`, `hw_NRM.png`) — identical structure to `Parts/rhf/`.
  - Rigid primitive convex colliders split cleanly between `HingeShroud_Base` (stationary) and `FlapPivot` (animated by `ModuleAeroSurface`), plus a colocated `OOPS_Flaps_VABOrganizer.cfg` patch routing `@PART[oops-af-*]:FINAL` to `deployableControlSurfaces`.
- **Phased Roadmap:**
  - **Phase 0 (Current Operator Gate):** Approve silhouette, mounting, `0°`-folded vs `85°`-spread deploy convention, chiral L/R pair architecture, `5` finishes, and target size scope (`5.0 m` hero -> `3`-size rollout).
  - **Phase 1 — Parametric 3D Blockout & Kinematics (`mods/OOPS_Parts/flaps/`):** Pure-Python `kinematics.py` + `test_kinematics.py` (asserting `0` hull/cheek/dorsal-shroud collisions across `0°–95°` and exact `R = D/2` teardrop saddle fit) + Blender `4.2.9 LTS` `AF-50` Forward & Aft L/R blockout (smooth rounded teardrop dome shroud, zero external actuator arms) + 4-state contact sheet + shroud/hinge/axial macro sheet + animated ping-pong deploy GIF.
  - **Phase 2 — High-Detail Geometry & Cycles PBR Look-Dev:** High-craft rounded teardrop fairing polish, CNC titanium rotary hinge knuckles, braided labyrinth cheek seal, all `5` `RHF`-matched Cycles PBR finishes, and side-by-side look-dev renders bolted directly onto an imported `RHF-50` + NFLV `5.0 m` tank stack.
  - **Phase 3 — UV Bake, `AF-50 'Peregrine'` `.mu` Prototype & Live KSP Belly-Flop Flight Test:** `2048×2048` Cycles bakes (`_DIFF`+Alpha Smoothness / `_NRM`), `io_object_mu` export for all `4` `AF-50` parts, `tools/mu_parser.py` (`0` errors), Craft Studio verify, and live KSP VAB + atmospheric drop/belly-flop/flip-and-burn verification (confirming `ModuleAeroSurface` pitch/roll/yaw authority and `Trajectories` integration).
  - **Phase 4 — Sibling Family Rollout (`AF-37 'Kestrel'` & `AF-75 'Condor'`) & Ecosystem Wiring:** Parametric export across approved diameters, `CTT` + `VABOrganizer` wiring, `MODS.md` Section 1 update, `tools/parts.py --rebuild`, and `tools/lint.py` `0/0`.

---

## 6. Decisions Requiring Operator Sign-Off Before Phase 1

1. **Rest vs. Deploy Pose (`0°` Retracted = Folded Inward/Dorsally, `Brakes/Deploy 85°` = Spread Broadside):** Confirm this convention (matches KSP `Brakes = High Drag` intuition, compact launch/landing default, and `SpeedBrake` curve peak at deployed deflection) vs. the inverse (`0°` = flat broadside, `Deploy` = fold inward).
2. **Chiral Port (`L`) & Starboard (`R`) Pair Architecture (`4` parts per diameter sharing `1` atlas):** Confirm dedicated Left/Right parts (zero KSP Mirror Symmetry TPS/fold-inversion bugs, pure stock `ModuleAeroSurface`, exact Block 2 swept planforms) vs. fore-aft symmetric single-part pair (`2` parts per diameter).
3. **Target Size Progression:** Confirm building **`AF-50 'Peregrine'` (`5.0 m`)** as Phase 3 Hero followed by **`AF-37 'Kestrel'` (`3.75 m`)** and **`AF-75 'Condor'` (`7.5 m`)** in Phase 4 — or narrow scope to `5.0 m` only / `3.75 m + 5.0 m` only.
4. **Forward Flap Mounting Profile:** Confirm **cylindrical `R = D/2` saddle with feathered teardrop cones** (mounts flush on `5.0 m` upper tank/bay below `RHF-50` lotus petals, and can be canted `~12°` onto fixed nosecones in VAB) vs. adding a dedicated `B9PartSwitch` ogive-tapered saddle variant on Forward flaps.
5. **Naming Heritage & Finishes:** Confirm the stooping-raptor naming (`Kestrel` / `Peregrine` / `Condor`) and all `5` `RHF`-matched finishes (`Starship TPS` default, `ReStock White + TPS`, `ReStock White`, `Dark Thermal`, `Bare Stainless`).
