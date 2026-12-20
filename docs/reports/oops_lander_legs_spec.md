# OOPS Aerospace — Articulated Landing Ring (`ALR` Series)
## Engineering Design & Visual Specification

**Target Mod Folder:** `GameData/OOPS_Parts/` (auto-badged by `OOPS_PartBadges.dll` as `[Mod: OOPS Aerospace]`, sorted into `Ground -> Landing Legs & Stabilizers` via `VABOrganizer`)  
**Naming Heritage:** Historic NASA/JPL & Lunar Planetary Landers (`ALR-06 'Surveyor'` through `ALR-37 'Intrepid'`, 5 sizes `0.625 m` – `3.75 m`)  
**Inspiration:** NASA JPL Mars Polar Lander / Phoenix / InSight low-slung tripod-braced flight hardware, scaled cleanly across all 5 practical lander diameters (`0.625 m`, `1.25 m`, `1.875 m`, `2.5 m`, `3.75 m`).

---

## 1. Visual Concept Library (Locked Direction)

| # | Sheet | Focus |
|---|---|---|
| 1 | [lander_ring_v4_slim_frame.jpg](../concepts/lander_ring_v4_slim_frame.jpg) | Locked `2.5 m` Hero Silhouette — `Slim CNC Flange` vs `Compact Rimless` |
| 2 | [lander_ring_v5_stowed.jpg](../concepts/lander_ring_v5_stowed.jpg) | Radially Stowed (`0%`) — `Slim Flange` vs `Compact Rimless` fairing fit |
| 3 | [lander_ring_v5_kinematics.jpg](../concepts/lander_ring_v5_kinematics.jpg) | Dual-Piston Triangle-Linkage Kinematics (`Stowed` / `Steep-Tall` / `Wide-Low`) |
| 4 | [spec_01_mechanism_cutaway.jpg](../concepts/spec_01_mechanism_cutaway.jpg) | Internal Cutaway — Ball-Screw, Coil Spring, Bellows, Flex-Coil, Clevis, Ankle |
| 5 | [spec_02_materials_weathering.jpg](../concepts/spec_02_materials_weathering.jpg) | Blender Cycles PBR Materials & Authentic Aerospace Weathering (`1`–`6`) |
| 6 | [spec_03_seven_size_family.jpg](../concepts/spec_03_seven_size_family.jpg) | Full 7-Diameter Structural Scaling Lineup (`0.625 m` – `7.5 m`) |
| 7 | [spec_04_variants_matrix.jpg](../concepts/spec_04_variants_matrix.jpg) | Selectable `B9PartSwitch` Matrix — Frames × Footpads (`#1/#3/#4/#6`) |
| 8 | [lander_ring_footpads.jpg](../concepts/lander_ring_footpads.jpg) | Footpad Macro Reference (`#1`–`#6`; selected `#1`, `#3`, `#4`, `#6`) |

---

## 2. Stack-Node Wrap-Collar Architecture (Zero Bulky Drum)

![Locked 2.5 m Hero — Slim CNC Flange vs Compact Rimless](../concepts/lander_ring_v4_slim_frame.jpg)

A key KSP assembly constraint is avoiding a tall cylindrical drum between the descent tank and the engine plate while still achieving real vertical triangulation between the upper leg hinge and the lower A-frame bracing anchors.

- **Stack-Node Plane (`Y ≈ 0`):** Both `node_stack_top` (`Y = +0.02 m` to `+0.06 m`) and `node_stack_bottom` (`Y = -0.02 m` to `-0.06 m`) sit right at the tank-to-engine-plate seam, adding negligible stack height.
- **Upward Wrap-Lug Geometry (`+Y`):** The four CNC-forged upper leg clevis brackets extend **upward (`+Y`) at the exact outer diameter** (`R = D/2`), hugging flush onto the lower cylindrical skirt of whichever propellant tank or probe bus sits on `node_stack_top` (the same wrap-collar technique used by ReStock LES/fairing shrouds).
- **Lower A-Frame Anchor Plane (`Y = 0`):** The paired diagonal side-strut clevises anchor directly at the bottom rim/engine-plate plane (`Y = 0`), creating a true vertical triangulation base `h` between upper and lower anchors.
- **`B9PartSwitch` Frame Subtype (`FrameStyle`):**
  1. **`Slim Flange` (Default):** Low-profile CNC-machined structural ring (`~4–6%` of diameter tall) with underside radial lightening pockets, bolted perimeter flange, and upward wrap-lugs.
  2. **`Compact Rimless`:** Disables the continuous ring mesh completely (`TRANSFORM` hide), leaving only the 4 forged upper wrap-lugs and 8 compact lower strut-anchor brackets bolted directly to the tank/engine-plate seam.

---

## 3. Internal Mechanical Drive, Coils & Dampers

![Internal Mechanism Cutaway — Ball-Screw, Spring, Bellows, Flex-Coil, Clevis & Ankle](../concepts/spec_01_mechanism_cutaway.jpg)

1. **Main Telescoping Barrel (`01`):**
   - Dark hard-anodized `Ti-6Al-4V` outer structural tube housing an internal precision **ball-screw / helical leadscrew** nested inside a **helical compression coil spring** driving a polished chrome-steel inner piston rod.
   - Mid-span **corrugated stainless-steel metallic bellows** acts as both a dust seal over the sliding rod and a visual crush-core/touchdown damper collar.
   - External **helical braided-steel & gold-Kapton coiled telemetry umbilical** spirals cleanly alongside the telescoping joint so touchdown contact sensors extend/retract from `0%` to `100%` with zero snagging.
2. **Upper Clevis Hinge & Rotary Actuator (`02`):**
   - CNC-machined `7075-T6` aluminum / dark-titanium clevis yoke with a precision stainless hinge pin, compact brushless rotary deployment actuator drum, and dark metallic `MoS2` (molybdenum disulfide) dry-film lubricant finish inside the bore.
3. **Paired Telescoping A-Frame Side Braces (`03`):**
   - Every diameter (`0.625 m` through `7.5 m`) carries paired telescoping diagonal bracing struts connecting both sides of the lower leg collar back to the flange rim via spherical titanium rod-end bearings (Heim joints).
   - Provides lateral shear/torsion stiffness on sloped landings and drives the splay-angle geometry.
4. **Auto-Leveling Spherical Ankle Ball-Joint (`04`):**
   - Captive titanium spherical ball-joint at the leg tip counter-rotates smoothly in the animation curve so all 4 footpads stay horizontal/parallel to the ground across the entire usable landing range.

---

## 4. Radial Stowage & Dual-Piston Kinematics

![Radially Stowed (0%) — Slim Flange vs Compact Rimless](../concepts/lander_ring_v5_stowed.jpg)

![Dual-Piston Triangle-Linkage Kinematics — Stowed, Steep/Tall, Wide/Low-Slung](../concepts/lander_ring_v5_kinematics.jpg)

### Exact Triangle-Linkage Physics
Each leg forms a closed 3D linkage between:
- **Anchor A** (upper wrap-lug hinge at `Y = +h`),
- **Anchor B₁ / B₂** (lower flange side-strut clevises at `Y = 0`, offset tangentially `±θ` on the rim), and
- **Joint C** (lower leg collar where the A-frame side struts meet the main barrel).

Controlling the **Main Leg Piston (`L_main`)** and **Paired Side Struts (`L_brace`)** independently dictates both height and splay angle:

| State | `L_main` (Main Leg) | `L_brace` (Side Struts) | Resulting Geometry | Use Case |
|---|---|---|---|---|
| **Stowed (`0%`)** | Retracted (min) | Retracted (min) | Folded straight up vertical (`0°`) flush against tank wall; footpads pivoted flat vertical | Compact fairing transit |
| **Steep / Tall** | Extended (long) | Short (retracted) | Lower struts pull ankle inward -> steep **`~28–32°`** leg angle, high belly clearance | Tall vacuum bells (`Poodle`, `Terrier`, `Neptune`) |
| **Nominal** | Extended (long) | Mid | Balanced **`~45°`** stance, good nozzle clearance + solid anti-tip width | General Mun/Minmus/Duna landers |
| **Wide / Low-Slung** | Extended (long) | Extended (long) | Lower struts push ankle outward -> wide **`~60–64°`** Mars Polar Lander stance, low CG | Steep slopes, high-wind/Duna landings, heavy base cores |

### KSP Implementation Strategy (Zero `ModuleWheelSuspension` Bounce)
To avoid KSP's notorious `ModuleWheelSuspension` trampoline/jitter bugs on slopes and physics load, all parts use **rigid animated primitive colliders** (capsule/box per leg + flat cylinder per footpad) with high crash tolerance (`12–16 m/s`, matching `RestockRigidLegs` reliability):
1. **Primary Animation (`ModuleAnimateGeneric`, `allowDeployLimit = true`, bound to `Gear` action group):**
   - `0%` = Stowed flush against tank wall -> `100%` = Deployed to target splay stance.
   - `Deploy Limit` slider (`50%`–`100%`) lets the player tune stance angle right in the VAB or in flight, with footpads counter-rotated level across the deployed range.
2. **Independent Stance / Extension Control (two clean options to finalize in Blender Phase 1):**
   - **Option 1 (Pure Stock — Zero Plugin Needed):** Two additive/separate `ModuleAnimateGeneric` clips on the same part:
     - Clip 1 (`Deploy Legs`, `Gear` group): Unfolds from radial stowed (`0%`) to nominal deployed (`100%`).
     - Clip 2 (`Stance Width / Side Struts`, `allowDeployLimit = true`): Independently extends/retracts the lower side-strut pistons & swings the triangle from **Steep/Tall (`0%`, ~30°)** -> **Wide/Low (`100%`, ~62°)** while keeping footpads level! *(Verify Unity animation layer blending in `io_object_mu` during Phase 1 test!)*
   - **Option 2 (Single Seamless Slider Fallback):** If KSP's legacy Animation component clips additive layers on one transform, map `Deploy Limit` continuously (`0%` Stowed -> `50%` Steep/Tall -> `100%` Wide/Low) or expose `Steep / Nominal / Wide` via `B9PartSwitch` + `Deploy` animation.

---

## 5. Selectable Footpads (`B9PartSwitch` on Every Diameter)

![Footpad Macro Reference (#1–#6; Selected #1, #3, #4, #6)](../concepts/lander_ring_footpads.jpg)

![Selectable B9PartSwitch Frame x Footpad Matrix](../concepts/spec_04_variants_matrix.jpg)

All 4 approved footpad geometries are parented under each leg's ankle gimbal transform and toggled cleanly via `B9PartSwitch` (`FootpadStyle`) on **all 7 sizes**:

| ID | Variant Name | Visual & Material Character | Best Fit |
|---|---|---|---|
| **`#1`** | **Ribbed Saucer** *(Default on `0.625–2.5 m`)* | Machined raw `7075` aluminum circular dish, 10 radial stiffening ribs, upturned ski lip, exposed titanium ball-joint | Classic JPL / Mars Polar Lander / general probes & landers |
| **`#3`** | **Octagonal Dust-Boot** | Beveled CNC octagonal aluminum/gunmetal plate with perimeter cleats + matte charcoal pleated EPDM rubber dust gaiter | Reusable modern landers / dusty Duna & atmospheric ops |
| **`#4`** | **Tri-Lobe Rocker Claw** | Articulated 3-toe titanium rocker sleds on a forged Y-yoke gimbal | Rocky terrain, `ParallaxContinued` boulder fields, steep craters |
| **`#6`** | **Heavy Twin-Web** *(Default on `3.75–7.5 m`)* | Wide circular bolted expedition plate with twin parallel machined top gusset webs & heavy traction rim | Heavy crewed landers, ISRU drops, planetary base cores |

---

## 6. Full 5-Diameter Structural Scaling Family (`0.625 m` – `3.75 m`)

![Full 7-Diameter Structural Scaling Lineup (0.625 m – 7.5 m)](../concepts/spec_03_seven_size_family.jpg)

Structural strength scales through genuine mechanical reinforcement (heavier tubes, corrugated bellows, cross-tie bars, and twin-tube parallel trusses on `3.75 m`) while keeping every ring low-profile (capped at `3.75 m` — `5.0 m` and `7.5 m` deferred/omitted):

| Part ID | VAB Title | Diameter | Flange H (m) | Wrap-Lug H (m) | Deployed Span (m) | Structural Class | Est. Mass (t) | Crash Tol. | CTT Tech Node |
|---|---|---|---:|---:|---:|---|---:|---:|---|
| `oops-alr-0625` | `ALR-06 'Surveyor'` | `0.625 m` | `0.04` | `0.12` | `~1.7 m` | Slim precision rim, thin single-tube leg + fine paired V-rods | `0.06` | `12 m/s` | `landing` |
| `oops-alr-125` | `ALR-12 'Viking'` | `1.25 m` | `0.07` | `0.20` | `~3.2 m` | CNC-ribbed slim flange, single telescoping tube w/ Kapton band + paired A-frame | `0.18` | `12 m/s` | `landing` |
| `oops-alr-1875` | `ALR-18 'Phoenix'` | `1.875 m` | `0.09` | `0.26` | `~4.4 m` | Bolted clevis flange, mid-weight barrel w/ corrugated bellows + paired A-frame | `0.34` | `14 m/s` | `advLanding` |
| `oops-alr-250` | `ALR-25 'InSight'` | `2.5 m` | `0.12` | `0.34` | `~5.6 m` | Underside-ribbed CNC flange, bellows + cross-tied A-frame + `0.70–1.35x` leg length | `0.58` | `14 m/s` | `advLanding` |
| `oops-alr-375` | `ALR-37 'Intrepid'` | `3.75 m` | `0.18` | `0.44` | `~8.0 m` | Double-flanged isogrid rim, **twin-tube parallel legs** + heavy paired A-frame | `1.25` | `15 m/s` | `heavyLanding` |

---

## 7. Blender Cycles PBR -> KSP (`Deferred`) Material Pipeline

![Blender Cycles PBR Materials & Aerospace Weathering Swatches (1–6)](../concepts/spec_02_materials_weathering.jpg)

We author museum-grade physical PBR materials in **Blender Cycles** first (for standalone high-res look-dev renders), then bake clean `2048×2048` texture atlases down to KSP's native `KSP/Bumped Specular` format (which renders with crisp specular/roughness separation under our installed **`Deferred`** renderer):

| # | Material | Blender Cycles PBR Definition | Baked KSP Diffuse Alpha (Smoothness) | Normal / Weathering Detail |
|---|---|---|---|---|
| **1** | **CNC Brushed 7075 Aluminum** | Anisotropic radial/linear brushed metal, subtle roughness variation (`0.25–0.38`) | `100–135` | Fine CNC pocket toolpath spirals, countersunk hex bolts, AO in lightening pockets |
| **2** | **Hard-Anodized Titanium (`Ti-6Al-4V`)** | Dark charcoal metallic (`Roughness 0.42–0.55`) + curvature-masked bright silver edge burnishing | `55–80` (edges `150`) | Bright raw-metal edge wear at chamfered clevises & pin bores; `MoS2` dry-lube sheen on hinge pins (zero orange rust) |
| **3** | **Pleated EPDM Rubber** | Matte charcoal dielectric (`Roughness 0.78–0.92`) | `15–30` | Molded bellows pleats + subtle dry regolith dust masked into concave folds |
| **4** | **Crinkled Gold Kapton / MLI** | High-metallic amber-gold with multi-scale Voronoi crinkle bump + glossy Kapton tape strip | `190–225` | Baked sharp foil crinkle normal map; subtle pin-vent holes |
| **5** | **Corrugated Stainless & Flex-Coil** | High-contrast machined stainless (`Roughness 0.22`), mirror-chrome inner piston (`0.08`), braided steel coil | `175–235` | Deep bellows normal map + diagonal wire-braid normal texture |
| **6** | **Thermal Tint & Regolith Dust** | Gradient straw-gold/blue temper tint near lower nozzle-facing clevises + matte dust in AO crevices | `20–45` (dusty zones) | Subtle plume heat tint + dry fine ochre/lunar dust in bolt recesses & footpad rim scuffs |

*(Optional `B9PartSwitch` Finish Subtype later: `Flight Hardware` default, `Clean Factory` zero-dust/wear, `Dark Thermal` matte charcoal ring.)*

---

## 8. Phased Implementation Roadmap (Post-Blender Install)

1. **Tooling Setup:** Install **Blender 4.2 LTS** + clone Taniwha's **`io_object_mu`** into Blender's add-ons directory.
2. **Phase 1 — Parametric `2.5 m` Blockout & Animation Render:** Build a Python-driven parametric Blender generator for `oops-llr-250` (`Slim Flange` + `Compact Rimless` + `#1/#3/#4/#6` pads), rig exact triangle-linkage kinematics, and render a **turntable + stow/deploy/steep-to-wide MP4/GIF** for visual sign-off (zero KSP files yet).
3. **Phase 2 — Cycles PBR Look-Dev & Texture Baking:** Apply the 6 Cycles PBR shaders, render macro hero stills matching `spec_02_materials_weathering.jpg`, and bake `2048×2048` `_DIFF` (with smoothness alpha) + `_NRM` maps.
4. **Phase 3 — Single `2.5 m` KSP `.mu` Prototype:** Export `oops-llr-250.mu` via `io_object_mu`, verify real 3D mesh parsing in **Craft Studio (`/studio`)**, and flight-test in KSP (`Gear` deploy, `Deploy Limit` steep vs wide, `B9PartSwitch` frames & footpads, slope settle stability).
5. **Phase 4 — Parametric 7-Size Rollout:** Drive all 7 diameters (`0.625 m`–`7.5 m`) from the validated generator, publish `GameData/OOPS_Parts/`, and document in `MODS.md`.
