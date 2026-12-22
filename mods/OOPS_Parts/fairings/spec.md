# OOPS Aerospace — Reusable Hinged Fairing (`RHF` Series)
## Engineering Design & Visual Specification (Phase 0)

**Target Mod Folder:** `GameData/OOPS_Parts/` (auto-badged by `OOPS_PartBadges.dll` as `[Mod: OOPS Aerospace]`, sorted into `Payload -> Fairings` / `Cargo Bays` via `VABOrganizer`)  
**Naming Heritage:** All-Time Strongest Bite Force Ladder — scaling physically with diameter from living record-holders to prehistoric apex jaws (`RHF-25 'Hippo'`, `RHF-37 'Saltie'`, `RHF-50 'Deinosuchus'`, `RHF-75 'Megalodon'`)
**Inspiration:** Rocket Lab Neutron symmetrical clamshell clearance combined with SpaceX Starship stainless-steel + hexagonal ceramic TPS metallurgy, engineered with real offset piano-clevis hinges, twin recessed linear actuators, stepped labyrinth thermal seams, and 3 auto-sizing internal payload decks.

---

## 1. Visual Concept Library

| # | Sheet | Focus |
|---|---|---|
| 1 | [concept_01_mechanisms.jpg](../renders/fairings/concept_01_mechanisms.jpg) | Opening mechanism trade study — **Option B (2-Leaf Clamshell)** selected |
| 2 | [concept_02_modularity.jpg](../renders/fairings/concept_02_modularity.jpg) | Height / modularity study — **Engine-plate-style discrete heights in 1 part** selected |
| 3 | [concept_03_finishes.jpg](../renders/fairings/concept_03_finishes.jpg) | Full 4-finish `B9PartSwitch` visual & thermal matrix (all 4 selected) |
| 4 | [concept_04_ssto_context.jpg](../renders/fairings/concept_04_ssto_context.jpg) | Full `3.75 m` reusable rocket SSTO orbital deployment context |
| 5 | [concept_05_hinge_and_decks.jpg](../renders/fairings/concept_05_hinge_and_decks.jpg) | Macro engineering cutaway — offset clevis hinge, twin actuators, labyrinth seam, and Payload Deck variants |
| 6 | [concept_06_four_size_family.jpg](../renders/fairings/concept_06_four_size_family.jpg) | True-scale 4-size family progression (`2.5 m` `Hippo` to `7.5 m` `Megalodon`) with constant physical tile gauge |
| 7 | [concept_07_hinge_redesign.jpg](../renders/fairings/concept_07_hinge_redesign.jpg) | Low-profile hinge trade study — **Option A (Flush Recessed Multi-Knuckle Piano Hinge)** selected |

![Hinge Mechanism, Thermal Seam & Payload Deck Variants](../renders/fairings/concept_05_hinge_and_decks.jpg)

![True-Scale 4-Size Family Progression](../renders/fairings/concept_06_four_size_family.jpg)

---

## 2. Core Mechanical & Kinematic Architecture

### 2.1 Parametric `N`-Jaw Clamshell Geometry (`2 / 2 / 3 / 4` Petals, `0°–90°`)
- **Outer Mold Line (OML):** Smooth **tangent-ogive nose cap** (`1.20 D` tall, blunt thermal nose radius `0.06 D`) seamlessly integrated above a height-selectable cylindrical lower barrel (`0.00 D` to `1.80 D`), split cleanly into **`N` symmetrical petals** scaling with diameter to keep per-petal mass and hinge bending loads realistic:
  - **`RHF-25 'Hippo'` (`2.5 m`) & `RHF-37 'Saltie'` (`3.75 m`):** `2` jaws (`180°` each, classic clamshell).
  - **`RHF-50 'Deinosuchus'` (`5.0 m`):** `3` jaws (`120°` each, tri-petal lotus bloom).
  - **`RHF-75 'Megalodon'` (`7.5 m`):** `4` jaws (`90°` each, Neutron-style quad-petal bloom).
- **Flush Recessed Multi-Knuckle Titanium Piano Hinges (Option A):**
  - Each petal `k` pivots around a tangent horizontal `MoS2`-lubricated steel hinge pin seated **flush at the outer mold line (`R ≈ D/2`)** inside a crisp chamfered groove in the machined base collar skirt — **zero bulky external blister**.
  - Interlocking CNC-forged `Ti-6Al-4V` piano knuckles (`5` knuckles/station on `2.5 m`, `7` on `3.75 m` & `5.0 m`, `9` on `7.5 m`) with recessed socket-head flange bolts and retaining end-caps give a completely smooth aerodynamic silhouette when closed (`0°`) and precision watchmaking/X-37B hatch mechanics when open (`0°–90°`).
  - Because `cos(pi / N) < 1` for every `N >= 2`, every point along every petal sits inboard of its tangent hinge axis — guaranteeing clean lift-and-separate kinematics across `0°–90°` with **zero neighbor-petal collision**, **zero overhang below `z = 0`**, and a **100% clear vertical axial payload bore**.
  - **Adjustable Opening Angle & Controls:** `ModuleOOPSHingedFairing` (in `OOPS_Parts.dll`, following the deterministic `ModuleOOPSArticulatedLeg` architecture) exposes dedicated **`Open` / `Close` / `Toggle`** PAW buttons and Action Groups, a live **`Open Angle` (`0°–90°`)** slider in the VAB, flight PAW, and kRPC `0.8.0` (`set_field_float`), plus a **VAB-only `Editor View` toggle (`Solid` / `Half Cutaway` / `Hidden`)** that hides one or both shells while building inside the bay and auto-restores solid shells on launch.
- **Twin Recessed Telescoping Actuators (Per Leaf — 4 Total per Part, 6 on `RHF-75`):**
  - True 2-body telescoping linkage (`ActuatorBarrel` + `ActuatorRod`) anchored via spherical Heim rod-ends between stationary lower clevises inside the base collar and forged gusset lugs on the inner leaf frame.
  - Braided stainless hydraulic flex lines + accordion elastomer rod wipers.
  - Pure-Python `kinematics.py` + `test_kinematics.py` asserts across `0°..90°` (`1°` steps):
    - `0` cylinder/shell/collar intersections
    - `>= 15%` rod engagement margin at `90°` (zero rod pull-out)
    - `>= 10 mm` stroke reserve at `0°` (zero bottom-out)
    - Exact `0.000 mm` rod-end pin alignment drift across full travel.
- **Labyrinth Thermal Seam & Cam-Hook Latches:**
  - Stepped tongue-and-groove overlapping flange along the full split seam prevents direct line-of-sight plasma jetting into the payload bay during reentry.
  - Recessed dark braided graphite/Inconel rope seal seated in the left-leaf groove.
  - Alternating machined titanium cam-hook latch pockets (left leaf) and striker pins (right leaf) — `3` to `6` latch stations scaling with selected height.
- **Interior Structure:** Machined aluminum-lithium orthogrid/isogrid stiffening ribs, primary curved frame rings aligned with hinge loads, dark acoustic/thermal liner panels, and routed latch wiring conduits.

---

## 3. Orthogonal `B9PartSwitch` Variant Matrix (1 VAB Part per Diameter)

Three independent `ModuleB9PartSwitch` selectors per part (`7 × 5 × 3 = 105` clean combinations, zero part-list clutter):

### 3.1 `FairingHeight` (Engine-Plate-Style Discrete Heights)
All 7 height variants share the stationary base collar, hinge pins, actuators, and single `0°–90°` hinge animation; switching height swaps the leaf sub-meshes (`PetalShell_P*`), updates `addedMass` and `addedCost`, and triggers `ModuleOOPSHingedFairing` to resize `4` stacked `ModuleCargoBay` spherical occlusion zones and refresh KSP drag cubes automatically.

| Subtype | Display Title | Ratio | `RHF-25` (`2.5 m`) | `RHF-37` (`3.75 m`) | `RHF-50` (`5.0 m`) | `RHF-75` (`7.5 m`) | Barrel / Ogive Split |
|---|---|---|---|---|---|---|---|
| `Short` | `Short` | `1.2 D` | `3.00 m` | `4.50 m` | `6.00 m` | `9.00 m` | `0.0 D` barrel + `1.2 D` ogive |
| `MedShort` | `Med-Short` | `1.6 D` | `4.00 m` | `6.00 m` | `8.00 m` | `12.00 m` | `0.4 D` barrel + `1.2 D` ogive |
| `Medium` *(default)* | `Medium` | `2.0 D` | `5.00 m` | `7.50 m` | `10.00 m` | `15.00 m` | `0.8 D` barrel + `1.2 D` ogive |
| `MedLong` | `Med-Long` | `2.5 D` | `6.25 m` | `9.38 m` | `12.50 m` | `18.75 m` | `1.3 D` barrel + `1.2 D` ogive |
| `Long` | `Long` | `3.0 D` | `7.50 m` | `11.25 m` | `15.00 m` | `22.50 m` | `1.8 D` barrel + `1.2 D` ogive |
| `ExtraLong` | `Extra Long` | `3.5 D` | `8.75 m` | `13.13 m` | `17.50 m` | `26.25 m` | `2.3 D` barrel + `1.2 D` ogive |
| `ComicallyLong` | `Comically Long` | `4.0 D` | `10.00 m` | `15.00 m` | `20.00 m` | `30.00 m` | `2.8 D` barrel + `1.2 D` ogive |

### 3.2 `Finish` (Texture + Normal Map Swaps — `Deferred`-Calibrated PBR)
Each finish swaps **both** `_MainTex` (`RGB` albedo + `Alpha` smoothness for `Deferred`) **and** `_BumpMap` (tangent-space normal map) so bare-metal finishes show clean welded panels with zero ghost hex-tile grout lines.

| Subtype | Exterior Dorsal | Exterior Windward Belly & Nose Cap | Hardware / Base Collar | Normal Map Set |
|---|---|---|---|---|
| `StarshipTPS` *(default)* | Segmented brushed `304L` stainless steel rings (`Smoothness 115–145`) with panel-to-panel tonal/roughness variation, circumferential TIG weld bands, longitudinal stringer panel lines, and subtle heat-blued lower seam | Matte charcoal hexagonal ceramic TPS tiles (`Smoothness 25–42`) terminating along a **staggered honeycomb tile bleed edge** offset asymmetrically past the clamshell split seam (zero artificial knife-cut seam line), wrapping into a dark RCC nose cap with stepped transition tiles | Anodized dark titanium flush piano hinges + bright silver edge-burnished chamfers | `half_tps_NRM` (staggered hex-tile boundary + weld/panel seams) |
| `ReStockWhite` | Segmented matte aerospace off-white composite panels (`Smoothness 50–70`) with subtle warm-grey panel breaks, charcoal structural accent bands, maintenance plates, and service stencils | Matte charcoal hexagonal TPS windward belly bleeding past the split seam along a **staggered hex-tile border** + dark carbon-carbon nose tip | ReStock satin grey flange + anodized dark flush hinges | `half_tps_NRM` |
| `DarkThermal` | Full 360° matte charcoal hexagonal ceramic TPS tiles | Full 360° matte charcoal hexagonal ceramic TPS tiles + dark RCC nose cap | Dark anodized titanium (`Dark Thermal` ALR / Big-S match) | `full_tps_NRM` (360° beveled hex tiles) |
| `BareStainless` | Full 360° brushed `304L` stainless steel with circumferential weld rings & subtle rivet rows | Full 360° brushed `304L` stainless steel with heat-tempered lower band | Satin machined `7075` aluminum collar + raw titanium hinge knuckles | `bare_metal_NRM` (smooth welded rings, zero tile grout) |

### 3.3 `PayloadDeck` (3 Internal Payload Adapter Variants + Live Auto-Sizing)
Swaps the stationary internal payload mount inside the base collar AND shifts `node_stack_bottom2` (inner payload attach node) to match the exact mounting plane. For **`TrussPedestal`** and **`DeployRail`**, `ModuleOOPSHingedFairing` inspects the part attached to `node_stack_bottom2` (`bulkheadProfiles` / node size) live in the VAB and swaps to the matching discrete top mounting ring / truss / rail-pedestal sub-mesh with zero texture distortion — plus a manual PAW selector (`Adapter Size: Auto / 0.625m / 1.25m / ...`).

| Subtype | Geometry & Visual Craft | Auto-Sizing Support | `node_stack_bottom2` Offset | Primary Use Case |
|---|---|---|---|---|
| `TrussPedestal` *(default)* | Open CNC aluminum spaceframe truss cone (PAF style), bolted top flange, central umbilical plug, visible dark avionics bay below | Yes (`Auto` + discrete ring/strut sub-meshes) | `+0.16 D` above base | Satellites, probes, upper stages needing clean standoff |
| `FlatBulkhead` | Low-profile radial-ribbed machined deck, flush recessed cargo tiedown rails, perimeter work-light strips, flush bolt ring | No (always flat) | `+0.05 D` above base | Maximum usable internal length; rovers and tall stacks |
| `DeployRail` | Twin machined axial guide rails with gold-anodized alignment rollers, aft spring-pusher yoke, and a raised CNC **mounting pedestal on top of the rail carriage** | Yes (`Auto` + discrete rail spacing & top pedestal ring) | `+0.14 D` above base | Rail-cradled probes, relay stacks, and Duna landers |

**Supported Auto-Size Mounting Rings per Diameter:**
- `RHF-25 'Hippo'` (`2.5 m`): `0.625 m`, `1.25 m`, `1.875 m` (default when empty: `1.25 m`)
- `RHF-37 'Saltie'` (`3.75 m`): `0.625 m`, `1.25 m`, `1.875 m`, `2.5 m` (default when empty: `1.875 m`)
- `RHF-50 'Deinosuchus'` (`5.0 m`): `1.25 m`, `1.875 m`, `2.5 m`, `3.75 m` (default when empty: `2.5 m`)
- `RHF-75 'Megalodon'` (`7.5 m`): `1.875 m`, `2.5 m`, `3.75 m`, `5.0 m` (default when empty: `3.75 m`)

---

## 4. Parametric 4-Size Family Progression, Descriptions & Balance

Hardware complexity scales authentically with diameter (hinge lug count, actuator pairs, rib bay density, and latch stations scale by tier rather than naively scaling one mesh). Thermal tolerance: `maxTemp = 2700 K`, `skinMaxTemp = 2900 K` (reusable orbital & high-energy Kerbin/Duna reentry rated).

| Part ID | VAB Title | Diameter | Jaws (`N`) | Hinges / Jaw | Actuators / Jaw | Base Mass (`Short` -> `Long`) | Cost (`Short` -> `Long`) | CTT Tech Node |
|---|---|---|---|---|---|---|---|---|
| `oops-rhf-250` | `RHF-25 'Hippo' Reusable Hinged Fairing (2.5m)` | `2.50 m` (`size2`) | `2` (`180°`) | `2` compact (`4` tot) | `2` (`4` tot) | `0.65 t` -> `1.35 t` | `2,200` -> `4,400` | `composites` |
| `oops-rhf-375` | `RHF-37 'Saltie' Reusable Hinged Fairing (3.75m)` *(Phase 3 Hero)* | `3.75 m` (`size3`) | `2` (`180°`) | `2` twin-gusset (`4` tot) | `2` (`4` tot) | `1.55 t` -> `3.20 t` | `4,200` -> `8,400` | `exoticAlloys` |
| `oops-rhf-500` | `RHF-50 'Deinosuchus' Reusable Hinged Fairing (5.0m)` | `5.00 m` (`size4`) | `3` (`120°`) | `2` heavy (`6` tot) | `2` heavy (`6` tot) | `2.90 t` -> `6.10 t` | `6,800` -> `13,600` | `aerospaceComposites` |
| `oops-rhf-750` | `RHF-75 'Megalodon' Reusable Hinged Fairing (7.5m)` | `7.50 m` (`size6`) | `4` (`90°`) | `2` triple-trunnion (`8` tot) | `2` heavy (`8` tot) | `6.20 t` -> `13.20 t` | `12,500` -> `25,000` | `advAerospaceEngineering` |

**Part Descriptions:**
- **`RHF-25 'Hippo'`:** *"After Accounting noticed we were throwing away perfectly good aerodynamic shells on every launch — and Range Safety noticed where they were landing — OOPS Aerospace bolted a pair of over-engineered titanium hinges to a nosecone and called it reusability. Named after Earth's grumpiest mammal, whose jaws similarly refuse to let go once latched."*
- **`RHF-37 'Saltie'`:** *"Named for the strongest measured bite still swimming, this 3.75 m clamshell is built for reusable SSTOs that intend to bring their nosecone back to the same continent they launched from. Features forged offset hinges, recessed hydraulic actuators, a labyrinth thermal seam rated for plasma that would politely evaporate lesser latches, and an internal adapter that figures out what size rocket you bolted to it."*
- **`RHF-50 'Deinosuchus'`:** *"When your payload bay is larger than the original VAB breakroom, jettisoning fairing halves stops being 'staging' and starts being 'weather'. Named after the Cretaceous super-croc that ate dinosaurs for lunch, its three reinforced lotus jaws swing a full 90 degrees clear so heavy interplanetary stacks can leave without taking the hinges with them."*
- **`RHF-75 'Megalodon'`:** *"At seven and a half meters across, this is less a payload fairing and more a mobile aircraft hangar with a heat shield glued to the front. Four Neutron-style quad petals backed by eight triple-trunnion forged hinge stations clamp shut with enough mechanical over-center authority to stay sealed even when Jeb forgets to close the doors before atmospheric interface."*

*(Compare: NFLV's fixed-size `NCR-N` `5 m` nose bay is `5.0 t` and `ECR-N` `7.5 m` is `8.5 t`; `RHF` `Medium` sits lighter/competitive for reusable SSTO mass fractions while adding adjustable `0–90°` clearance, 5 heights, 4 finishes, and 4 payload decks.)*

---

## 5. KSP Engineering & `OOPS_Parts.dll` Architecture

- **Mesh & Animation Hierarchy (`io_object_mu`):**
  - Stationary base collar + `Deck_Flat` + discrete auto-sizing `Deck_Truss_*` and `Deck_Rail_*` transforms (`0.625 m`–`5.0 m` by diameter).
  - `HingePivot_L` / `HingePivot_R` animated smoothly `0° -> 90°` (`RHF_Deploy` clip). Under each pivot: `Leaf_L_Short`..`Leaf_L_Long` (and `Leaf_R_*`) + corresponding rigid primitive box/capsule colliders toggled in sync by `B9PartSwitch` so closed and open shells have exact collision without overlapping inactive variants.
  - Animated 2-body actuator transforms (`ActuatorBarrel_*` pitching cleanly around lower trunnions; `ActuatorRod_*` telescoping along barrel axis and pitching cleanly onto upper leaf clevises).
- **Dynamic Aero & Thermal Shielding (`ModuleOOPSHingedFairing` in `OOPS_Parts.dll`):**
  - Drives `RHF_Deploy` deterministically across VAB/Flight with dedicated `Open`/`Close`/`Toggle` controls, live `Open Angle` (`0°–90°`) slider, smooth deploy speed, Cargo Bay action group, and full kRPC `0.8.0` PAW reflection.
  - Detects the attached payload size on `node_stack_bottom2` (`bulkheadProfiles` / node size) live in the VAB (persisted for flight, with manual override) and toggles the matching discrete `TrussPedestal` or `DeployRail` adapter sub-mesh.
  - Listens to `FairingHeight` (`B9PartSwitch` subtype change) and dynamically updates 2–3 stacked `ModuleCargoBay` spheres (`lookupCenter`, `lookupRadius`) and triggers `DragCubes.ForceUpdate` so shorter fairings pay lower aerodynamic drag and taller fairings cleanly shield every payload part up to the tip.
- **Texture Colocation & Packing (`2048×2048` PBR Bakes):**
  - Dedicated texture atlas per finish family colocated inside `GameData/OOPS_Parts/Parts/rhf/`:
    - Exterior OML + interior isogrid + hinge hardware packed efficiently with **extra texel density allocated specifically to the hinge blisters, forged clevises, actuator hardware, labyrinth thermal seam, and payload decks** (so close-up VAB & orbital inspection looks razor sharp!).
    - Separate colocated `_DIFF.png` (albedo + Smoothness in Alpha) and `_NRM.png` maps for `half_tps`, `full_tps`, and `bare_metal` normal sets.

---

## 6. Phased Execution Plan

1. **Phase 0 (Current Gate):** Operator reviews [concept_05_hinge_and_decks.jpg](../renders/fairings/concept_05_hinge_and_decks.jpg) and approves this specification.
2. **Phase 1 — Parametric 3D Blockout & Kinematics (`mods/OOPS_Parts/fairings/`):** Pure-Python `kinematics.py` + `test_kinematics.py` (`0` collisions / `0` rod pull-out across `0°–90°` and all 5 heights) + Blender `4.2.9 LTS` `RHF-37 'Saltie'` blockout + 4-state contact sheet + hinge/seam macro sheet + 3-deck & 5-height comparison + animated `0°–90°` ping-pong GIF.
3. **Phase 2 — High-Detail Geometry & PBR Look-Dev:** High-craft CNC hinge knuckles, actuators, braided hoses, labyrinth thermal lip, cam-hook latches, all 3 payload decks (with auto-size rings), Cycles PBR procedural shaders across all 4 finishes (`StarshipTPS`, `ReStockWhite`, `DarkThermal`, `BareStainless`), high-res macro renders, and **side-by-side / stacked look-dev renders against real KSP/ReStock/CryoTanks `3.75 m` `.mu` + `.dds` tanks and `ALR-37` hardware** imported directly from `GameData` via `io_object_mu`.
4. **Phase 3 — High-Density UV Bake, `ModuleOOPSHingedFairing`, & `RHF-37 'Saltie'` `.mu` Prototype:** `2048×2048` Cycles bake (`_DIFF` + 3 `_NRM` sets), `io_object_mu` export, `tools/mu_parser.py` (`0` errors), Craft Studio + live KSP VAB/pad/reentry test on `RHF-37 'Saltie'`.
5. **Phase 4 — Full 4-Size Rollout (`2.5 m`, `3.75 m`, `5.0 m`, `7.5 m`) & Ecosystem Wiring:** Parametric export across all 4 sizes, `CTT` + `VABOrganizer` wiring (`0` `Misc`), `MODS.md` update, `tools/parts.py --rebuild`, and `tools/lint.py` `0/0`.
