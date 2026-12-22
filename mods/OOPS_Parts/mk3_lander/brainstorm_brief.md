# OOPS Aerospace — `Mk3 Lander Can` (`3.75 m`, 3 Crew)
## Wave 1 Lead Industrial & IVA Feature Blueprint (Phase 0 Brainstorm Brief)

**Part ID:** `oops_mk3_lander_can` | **VAB Title:** `Mk3 Lander Can` *(internal designation: `LC-37 'Pathfinder'`)*  
**Mod Pack:** `GameData/OOPS_Parts/Parts/mk3_lander/` (`[Mod: OOPS Aerospace]` via `OOPS_PartBadges.dll`)  
**Visual Lineage:** Nertea's `ReStock` (`Mk2 Lander Can`), `Near Future Spacecraft` (`Amalthea` / `Elara` / `Tethys`), and `Stockalike Station Parts Expansion Redux` (`SSPXr`), matched to OOPS Aerospace's `ALR-37 'Intrepid'` landing rings and `RHF-37 'Saltie'` reusable fairings.  
**Target Role:** Flagship `3.75 m` 3-Kerbal expedition cabin bridging the gap between the stock `2.5 m` 2-crew `Mk2 Lander Can` (`1.355 t`) and heavy `6–7` crew reentry pods (`Elara` `4.58 t`, `Amalthea` `5.694 t`) — purpose-built for crewed Duna landers, pressurized 6-wheel Duna expedition rovers with roof-mounted coaxial scout drones, and lightweight high-Δv ascent stages.

---

## 1. Ground-Truth KSP Ecosystem Audit & Part Balance

Grounded directly in live `GameData` configs (`Squad/Parts/Command/mk2LanderCan_v2`, `ReStock/Patches/Command/restock-command-pods.cfg`, `NearFutureSpacecraft/Parts/Command/command-pods/command-mk4-1.cfg`, `command-375-biconic-1.cfg`, `command-25-landing-1.cfg`).

| Parameter | Stock/ReStock `Mk2 Lander Can` | NFS `Tethys` (`command-25-landing-1`) | NFS `Elara` (`command-375-biconic-1`) | NFS `Amalthea` (`command-mk4-1`) | **OOPS `Mk3 Lander Can` (Target)** |
|---|---:|---:|---:|---:|---:|
| **Diameter (Bot / Top)** | `2.5 m` / `2.5 m` | `2.5 m` / `1.25 m` | `3.75 m` / `0.625 m` | `3.75 m` / `1.25 m` | **`3.75 m` / `2.5 m`** *(+`2.5 m` aft in Rover)* |
| **Stack Height (`H / D`)** | `1.156 m` (`0.46`) | `1.942 m` (`0.78`) | `3.941 m` (`1.05`) | `3.011 m` (`0.80`) | **`2.15 m` (`0.57`)** *(squat, low-CG lander)* |
| **Crew Capacity** | `2` | `3` | `6` | `7` | **`3`** *(Pilot + Scientist + Engineer)* |
| **Dry Mass (`t`)** | `1.355 t` | `2.443 t` | `4.580 t` | `5.694 t` | **`2.75 t` Lander / `2.65 t` Rover / `2.40 t` Stripped** |
| **MonoPropellant** | `40` (`0.16 t`) | `210` (`0.84 t`) | `125` (`0.50 t`) | B9 tank | **`120` (`0.48 t`, `3.23 t` wet Lander)** |
| **Electric Charge** | `100` | `140` | `300` | `600` (`1500` patched) | **`300`** *(+ internal fuel-cell/bay room)* |
| **Reaction Wheel** | `15 kNm` (`0.75 EC/s`) | `18 kNm` (`1.0 EC/s`) | `30 kNm` (`3.0 EC/s`) | `30 kNm` (`3.0 EC/s`) | **`24 kNm` (`1.5 EC/s`)** |
| **Built-In RCS** | None | Optional nodes | `16` jets, `1.5 kN`, `240/170 s` | Optional nodes | **`16` flush corner-quad jets, `1.5 kN`, `240/170 s`** |
| **Crash / Thermal** | `20 m/s` / `1200–2000 K` | `60 m/s` / `1400–2400 K` | `48 m/s` / `1500–2400 K` | `25 m/s` / `1200–2400 K` | **`22 m/s` / `1200–2000 K`** *(`2200 K` Dark Thermal)* |
| **Cargo / Inventory** | Animated side doors, `2` slots (`100 L`) | None | `ModuleCargoBay` | None | **Twin hinged `ModuleCargoBay` lockers + `3` slots (`240 L`)** |
| **Control Points** | `Up`, `Forward`, `Reversed` | `Up` | `Up` | `Up` | **`Up`, `Forward (90,0,0)` Rover, `Reversed`** |
| **Probe Control Point** | `2` crew, single-hop | `2` crew, single-hop | `2` crew, single-hop | `3` crew, multi-hop | **`2` crew, multi-hop (`True`)** *(flies scout drone!)* |
| **Tech / Cost / VAB** | `heavyCommandModules` / `$3,250` | `commandModules` / `$4,250` | `heavyCommandCenters` / `$8,650` | `heavyLanders` / `$9,000` | **`heavyLanders` / `$6,400` / `Pods -> Landers`** |

### Stack Nodes & Orthogonal `B9PartSwitch` Architecture
- **Stack Nodes:**
  - `node_stack_bottom = 0.0, -0.85, 0.0, 0.0, -1.0, 0.0, 3` (`3.75 m` descent stage / `ALR-37` ring seam; active in `Lander` & `Stripped Ascent`).
  - `node_stack_top = 0.0, +1.30, 0.0, 0.0, 1.0, 0.0, 2` (`2.5 m` top docking collar in `Lander`/`Stripped`; converts visually to flush roof helipad/drone-dock pad in `Rover`, plus concentric `0.625 m`/`1.25 m` visual target markings).
  - `node_stack_aft = 0.0, +0.18, -1.65, 0.0, 0.0, -1.0, 2` (`2.5 m` rear bulkhead node toggled active in `Rover` mode for bolting a `2.5 m` rover lab, battery/RTG sled, or cargo deck).
- **Orthogonal `ModuleB9PartSwitch` Selectors (1 VAB part, zero clutter):**
  1. **`ChassisMode`:** `Lander` (default, `2.75 t`, full `3.75 m` outer fairing + twin hinged `ModuleCargoBay` lockers) | `Rover` (`2.65 t`, NASA-SEV sloped cab + twin chassis rails + wheel-arch flats + rear `2.5 m` bulkhead) | `Stripped Ascent` (`2.40 t`, exposed gold MLI octagonal pressure hull + dark titanium load trusses).
  2. **`Finish`:** `ReStock White` (default) | `Dark Thermal` (`ALR-37`/`RHF-37` charcoal ceramic TPS match) | `Gold MLI / Bare Metal`.
  3. **`RCSBlock` (Optional toggle):** `Integrated Quad RCS` (default, 16 jets flush in 4 corners) | `Clean / No RCS` (`-0.08 t` mass trim for pure rover builds).
- **Life Support & Mod Hooks:** Automatic `Snacks` patch (`300` Snacks / `0` Soil), `FreeIva`-compatible circular hatches on top (`+Y`), aft (`-Z` in Rover), and ventral floor (`-Y`), `ModuleColorChanger` warm interior window glow + dual-beam LED exterior floodlights bound to `Light`, and `FlagDecal` panel on dorsal/flank hull.

---

## 2. Shared Visual Style Bible (Master Lock for All 5 Wave 2 Artists)

All 5 Wave 2 concept sheets **must depict the exact same spacecraft design** so the sheets read like one cohesive Nertea/OOPS Aerospace art book:

- **Core Silhouette DNA (Never Violate):**
  - Low-slung, muscular, faceted **chamfered-octagonal pressurized core** (`3.75 m` base diameter, `2.15 m` tall, tapering to a `2.5 m` circular upper docking/roof collar) — unmistakably the big 3-crew brother of ReStock's `Mk2 Lander Can`.
  - **Signature Forward Brow:** Wide, aggressively **downward-canted panoramic touchdown window array** (`3` faceted recessed panes: a wide central trapezoidal windshield flanked by two angled cheek windows canted `-28°` downward, plus twin narrower lower chin/foot-view landing ports directly beneath the console line) framed in heavy dark gunmetal-anodized cast mullions.
  - **Surface Grammar (Nertea ReStock / NFS / SSPXr):** Clean matte aerospace composite panels with crisp geometric bevels, recessed fastener dimples, dark charcoal structural ring frames (`#34383F`), satin aluminum collar flanges, flush yellow/black hazard chevrons (`#E0A82E` / `#1D1F22`) at hatches/bays, and authentic spaceflight weathering (satin metallic chamfer edge-burnishing, `MoS2` dark hinge pins, faint RCS plume soot around nozzles, fine dry ochre regolith dust in crevices — **never** orange junkyard rust or chipped sci-fi war paint).
- **Locked PBR Color Palette (`Deferred`-calibrated):**
  - **ReStock Aerospace White:** `#E5E6E3` (matte-satin composite, subtle `#D6D8D4` tonal panel variation)
  - **Gunmetal Structural Frame / Mullions:** `#353940` (hard-anodized titanium/aluminum, bright `#B8C0C8` chamfer wear)
  - **Dark Thermal TPS Charcoal:** `#25282D` (matte hexagonal/tiled ceramic thermal coat)
  - **Kapton Gold MLI:** `#C9972C` to `#E8BE54` (faceted, crinkled metallic thermal foil)
  - **Safety Caution Amber / Yellow:** `#E5A924` (EVA grab rails, hatch stripes, switch guards)
  - **IVA Console Slate & Backlight:** `#2B2F36` panels, `#3CE878` emerald nominal telemetry, `#FF9E2C` amber warning/warm cabin lamps, `#4AC8FF` cyan orbital MFD tracks.
- **Kerbal Scale & Tone:** When Kerbals appear (IVA seats or Duna hero scenes), depict them as authentic KSP Kerbals (compact `~0.95 m` proportions, iconic round expressive green heads in IVA without helmets or inside crisp white-and-orange ReStock EVA bubble helmets outdoors) — charming yet grounded in serious, photorealistic industrial spacecraft rendering.
- **Universal Negative Guardrails (Apply to Every Sheet):** No glossy cartoon plastic; no glowing blue Tron neon strips; no Warhammer/cyberpunk greeble clutter; no orange rust; no unreadable gibberish AI pseudo-text (every callout label and Easter egg string must be cleanly spelled in crisp sans-serif aerospace lettering).

---

## 3. Domain 1 — Sheet 1: Exterior Silhouettes & 3 Chassis Variants

### Architectural Design (`Lander` / `Rover` / `Stripped Ascent`)
1. **`Lander` Mode (Default, `2.75 t` dry, `3.75 m` bottom / `2.5 m` top, `2.15 m` tall):**
   - Full `3.75 m` octagonal-cylindrical outer thermal shroud wrapping the pressurized cabin cleanly down to a machined `3.75 m` bolted base ring (sits seamlessly atop `3.75 m` tanks and `ALR-37 'Intrepid'` wrap-collar lugs).
   - Port and starboard shroud flanks form twin flush-closing curved clamshell cargo bay doors (closed seamlessly in silhouette, panel seam + latch handles visible).
   - Front face showcases the signature downward-canted panoramic 3-pane upper windshield + twin lower touchdown floor windows, centered above the recessed oblong EVA hatch and tucked-in landing porch.
   - Upper `2.5 m` docking deck features a ReStock common circular hatch, flush perimeter tie-down lugs, and 4 chamfered corner pockets housing flush quad RCS thruster pods.
2. **`Rover` Mode (`2.65 t` dry, NASA-SEV Inspired Expedition Cab):**
   - Strips away the lower `3.75 m` cylindrical tank skirt and side clamshell shrouds to expose a **purpose-built pressurized planetary rover cab** (`~2.45 m` chassis width × `~3.20 m` fore-aft footprint).
   - Forward cockpit pitches visually into a sleek **NASA SEV sloped panoramic glasshouse** (`-28°` downward field of view directly onto the front wheel contact patch), with dual recessed bumper floodlights and a heavy anodized front brush-guard / tow-bar lip.
   - Twin deep CNC-machined dark-aluminum **longitudinal C-channel chassis rails** run under the belly with flat vertical **wheel-arch mounting plates** on port and starboard flanks (pre-indexed bolt grids for 4-wheel or 6-wheel suspension bogies).
   - Rear terminates in a clean flat **`2.5 m` vertical structural bulkhead** ringed with a ReStock circular crew hatch and docking/module bolt flange so a `2.5 m` rover lab, power sled, or cargo deck attaches seamlessly flush.
   - Flat top roof (`2.5 m` circular pad) carries crisp yellow/white concentric **helipad / coaxial scout drone charging-pad markings** and recessed tie-down eyes.
3. **`Stripped Ascent` Mode (`2.40 t` dry, `-0.35 t` Mass Savings):**
   - Strips all outer composite shells, fairing doors, and rover chassis rails, revealing the raw **octagonal welded aluminum-lithium pressure cabin** wrapped in **crinkled gold Kapton MLI foil blankets** held down by thin titanium retainer straps.
   - Open **dark-anodized tubular titanium spaceframe trusses** bridge the `2.5 m` top ring and `3.75 m` bottom load ring (with 4 corner vertical columns carrying the quad RCS pods).
   - Exposed white/carbon-wrapped spherical **monopropellant & helium COPVs**, braided stainless feed lines, avionics radiator cold-plates, and bare dark window frames give pure Apollo LM Ascent Stage / barebones high-Δv efficiency.

### Wave 2 Visual Artist Prompt — Sheet 1
- **Target File:** `mods/OOPS_Parts/renders/mk3_lander/concept_01_chassis_variants.jpg`
- **Aspect Ratio:** `16:9` widescreen technical industrial design concept sheet on a clean light-neutral studio drafting backdrop (`#DCE0E4`) with subtle engineering gridlines and crisp dark-slate title block (`OOPS AEROSPACE — MK3 LANDER CAN (3.75m, 3 CREW) // CHASSIS VARIANTS`).
- **Prompt Brief:**
  > Ultra-detailed 3D aerospace industrial design concept sheet for a Kerbal Space Program mod part: the **OOPS Aerospace Mk3 Lander Can** (`3.75m` diameter, 3-crew big brother to Nertea's ReStock Mk2 Lander Can and Near Future Spacecraft pods). Clean studio key lighting, photorealistic matte aerospace composite white, dark anodized gunmetal frame ribs, satin machined aluminum collars, and crinkled gold Kapton MLI foil — zero cartoon gloss, zero orange rust.
  >
  > **Layout — 3 large side-by-side 3/4 hero isometric views across the upper 70%, with matching crisp orthographic side/front silhouette elevation schematics + a tiny scale-comparison bar (`Mk1 1.25m` | `Mk2 2.5m` | `Mk3 3.75m`) along the bottom 30%:**
  > 1. **Left Panel (`VARIANT 1: LANDER — 3.75m / 2.75t`):** Low-slung, muscular chamfered-octagonal `3.75m` base tapering to a `2.5m` circular top hatch collar (`2.15m` tall). Matte ReStock off-white thermal composite panels with dark gunmetal frame ribs, twin flush-mounted curved side cargo bay doors with recessed latches, signature downward-canted panoramic 3-pane upper windshield plus twin lower chin touchdown windows with warm interior glow, recessed oblong front EVA hatch, and 4 flush dark-shielded corner quad RCS thruster blocks.
  > 2. **Center Panel (`VARIANT 2: ROVER — NASA-SEV CAB / 2.65t`):** Same pressurized core and signature downward-canted panoramic glasshouse nose transformed into a rugged planetary expedition rover cab (outer cylindrical skirt removed). Twin machined dark-aluminum longitudinal C-channel chassis rails underneath, flat armored wheel-arch mounting pads on port/starboard flanks, protective front bumper with recessed LED headlights, clean flat `2.5m` rear bulkhead with circular crew pass-through hatch, and a flat circular `2.5m` roof pad painted with crisp yellow/white concentric drone landing-pad target markings.
  > 3. **Right Panel (`VARIANT 3: STRIPPED ASCENT — BARE MLI / 2.40t`):** Outer aerodynamic shell and side doors stripped away to save mass, revealing the faceted octagonal pressure vessel wrapped in realistic crinkled specular gold Kapton MLI thermal blankets strapped beneath dark-anodized titanium spaceframe load trusses connecting the `2.5m` top ring to the `3.75m` bottom ring, with exposed spherical monopropellant COPV tanks, braided steel propellant lines, and corner quad RCS clusters.
  >
  > Crisp dark technical callout arrows with legible sans-serif labels (`3.75m BASE NODE`, `2.5m TOP / DRONE PAD`, `CANTED TOUCHDOWN WINDOWS`, `SIDE CARGO BAY DOORS`, `CHASSIS RAILS & WHEEL-ARCH FLATS`, `2.5m REAR BULKHEAD`, `GOLD MLI + TITANIUM TRUSSES`). Clean, sharp, museum-grade aerospace drafting aesthetic.

---

## 4. Domain 2 — Sheet 2: Exterior Micro-Hardware, Functional Bays & Built-In RCS

### Architectural Design (Functional Mechanisms & Surface Details)
1. **Twin Hinged Side `ModuleCargoBay` Instrument Lockers (Port & Starboard, `Lander` mode):**
   - Double-leaf or top/side-hinged curved doors (`ModuleAnimateGeneric` synchronized with dual `ModuleCargoBay` occlusion volumes) swinging open `105°` on machined twin-bar hinges with miniature hydraulic/gas stay struts.
   - Interior bay cavity (`~0.55 m` deep × `1.35 m` wide × `1.45 m` tall) lined with light-grey orthogrid backing plates, removable perforated aluminum shelves, Velcro/bungee tiedown rails, recessed warm-white LED strip work-lights, and modular DIN/power breakout ports — visually demonstrated packed with realistic KSP-scale hardware (an `RTG` finned canister, `Z-400` battery pack, `Gravioli` / `Seismometer` science boxes, and a folded relay dish).
2. **Recessed EVA Hatch & Fold-Out Landing Porch:**
   - ReStock-style oblong rounded-rectangle pressure hatch seated in a beveled thermal alcove with a mechanical twist-cam handle, twin round peep-port glazing, and high-visibility yellow/black caution striping (`EVA HATCH // DEPRESSURIZE BEFORE OPENING`).
   - Directly beneath the hatch sill sits a compact **fold-out grated titanium landing porch** (`~0.85 m` wide × `0.45 m` deep) flanked by knurled yellow-anodized tubular **EVA grab-bars** and a serrated **metallic boot-scraper grate** welded along the outer porch lip (engineered specifically to knock clinging red Duna dust off Kerbal EVA boots before re-entering the cabin!). Below the porch lip sit clean recessed telescoping ladder rungs.
3. **Nertea-Style Flush Corner Quad RCS Thruster Blocks (`ModuleRCSFX`):**
   - Four chamfered dark-anodized titanium corner housings recessed flush into the `45°` shoulder facets near the center-of-mass band (mirroring Nertea's `Elara` / `NearFutureSpacecraft` quad thruster clusters).
   - Each housing carries `4` precision conical titanium bell nozzles (`up/down/left/right` + roll/fore-aft authority = `16` jets total, `1.5 kN`, `240 s` vac) seated inside contoured **dark charcoal pyrolytic-graphite thermal exhaust blast shields** showing subtle realistic plume soot darkening and tiny yellow/black `CAUTION: RCS EXHAUST` stencils.
4. **Recessed LED Landing & Rover Floodlights:**
   - Dual-mode recessed light pods shielded behind beveled titanium stone-guard bezels: (a) two downward-aimed wide-angle cool-white (`5500 K`) **touchdown floodlights** mounted along the lower chin skirt illuminating the ground directly below the footpads, and (b) twin forward-canted **high-output LED rover driving headlights** + amber marker clearance lights integrated into the brow/bumper cheeks.
5. **Umbilical Ports, Caution Stencils & Roof Drone-Dock Pad:**
   - Recessed swing-door **ground/stage umbilical cluster** near the lower aft quadrant with color-coded machined quick-disconnect couplings (`MP` yellow, `EC/PWR` cyan, `DATA` white, `ECS/O2` green) and braided pigtail sockets.
   - Crisp ReStock-grade micro-stencils (`NO STEP`, `LIFT HERE`, `CAUTION: HOT`, `OOPS AEROSPACE`, `LC-37`).
   - **Roof Coaxial Scout Drone Dock Pad (`2.5 m` Upper Deck in Rover Mode):** Circular machined non-skid deck ringed by low chamfered docking guide rails, crisp yellow/white `"H / DRONE PAD"` concentric alignment reticle, flush spring-pin **inductive/contact charging strips**, four folding spring-clamp skid latches to lock a small coaxial electric drone securely while driving over rough Duna craters, and a tiny folding mast anemometer/Wi-Fi telemetry stub.

### Wave 2 Visual Artist Prompt — Sheet 2
- **Target File:** `mods/OOPS_Parts/renders/mk3_lander/concept_02_microhardware_bays.jpg`
- **Aspect Ratio:** `16:9` widescreen engineering macro-detail breakdown sheet on a clean studio light-grey drafting background (`#DCE0E4`), title bar: `OOPS AEROSPACE — MK3 LANDER CAN // MICRO-HARDWARE, CARGO LOCKERS & RCS`.
- **Prompt Brief:**
  > Photorealistic aerospace hardware engineering detail sheet (5 crisp labeled macro cutaway/closeup panels arranged in an editorial grid) showcasing the mechanical sub-assemblies of the **OOPS Aerospace Mk3 Lander Can** (`3.75m`, Nertea ReStock / Near Future Spacecraft visual quality). Crisp machined 7075 aluminum, dark anodized titanium, matte off-white thermal composite, yellow-anodized grab bars, subtle edge wear and dry dust patina — zero junkyard rust, zero neon glow.
  >
  > **5 Distinct Labeled Macro Panels:**
  > 1. **Large Left Panel (`SIDE INSTRUMENT LOCKER — OPEN`):** Close-up 3/4 view of the Mk3 Lander Can's curved port side cargo bay with its twin hinged clamshell doors swung open `105°` on precision struts. Inside the orthogrid aluminum locker illuminated by warm recessed LED strip lights: mounted finned dark-grey RTG canister, yellow-striped square battery pack, compact science sensor boxes, tiedown rails, and braided power harnesses.
  > 2. **Top-Center Panel (`EVA HATCH, FOLD-OUT PORCH & BOOT-SCRAPER`):** Close-up of the recessed ReStock-style rounded oblong EVA airlock hatch with mechanical latch bar, yellow/black caution striping (`EVA HATCH`), yellow-anodized tubular grab-bars, and a deployed grated titanium landing porch featuring a serrated metallic boot-scraper grid lightly dusted with fine rusty-red Duna dirt.
  > 3. **Top-Right Panel (`FLUSH CORNER QUAD RCS BLOCK`):** Tight macro of a chamfered corner recess housing 4 conical titanium RCS thruster bells embedded in sculpted dark charcoal thermal exhaust blast shields with faint realistic soot darkening, recessed socket bolts, and tiny crisp yellow/black stencil (`RCS EXHAUST`).
  > 4. **Bottom-Center Panel (`RECESSED LED FLOODLIGHTS & UMBILICAL CLUSTER`):** Split detail showing (a) recessed dual-beam LED landing/rover floodlight clusters behind machined titanium stone-guard grilles emitting crisp warm/cool beams, and (b) a recessed service panel with color-coded quick-disconnect umbilical plugs (`PWR`, `MP`, `DATA`, `ECS`) and crisp aerospace `NO STEP` / `OOPS AEROSPACE` stencils.
  > 5. **Bottom-Right Panel (`ROOF DRONE-DOCK & CHARGING PAD`):** Elevated 3/4 view of the flat `2.5m` rover roof deck featuring crisp yellow/white concentric drone landing target markings (`DRONE PAD`), flush copper/gold spring-contact charging pads, four low-profile folding skid-clamp latches, and a compact telemetry whip antenna.
  >
  > Sharp technical leader lines and legible sans-serif annotations throughout. Consistent studio lighting matching Sheet 1.

---

## 5. Domain 3 — Sheet 3: Uber-Detailed 3-Seat IVA Forward Flight Deck

### Architectural Design (3-Seat Cockpit Ergonomics & Nertea / SSPXr Craft)
Designed explicitly for Unity/`io_object_mu` `INTERNAL` geometry (`~3.15 m` clear internal width, `~1.85 m` clear vertical height), compatible with `NearFutureProps` (`NF_SCRN_*`, `NF_SW_*`, `NF_Seat_*`), `MAS` / `RPM` glass cockpit MFDs, and `FreeIva` cabin traversal.

1. **Tri-Seat Tiered Layout (Zero Sightline Blockage):**
   - **Seat 01 — Pilot (Center-Forward, Low-Slung):** Seated directly on centerline (`X = 0.00 m`, `Z = +0.55 m`, floor level `Y = -0.52 m`) leaning slightly forward toward the compact sculpted central pedestal. Eyes align squarely with the **downward-canted panoramic windshield and twin lower chin touchdown windows**, granting an unobstructed view of the landing zone below and the horizon/rover terrain directly ahead. Equipped with left-hand 3-axis translational **RCS T-handle / hover throttle** and right-hand 3-axis rotational **flight stick** with red `ABORT / STAGE` guarded cap.
   - **Seat 02 — Scientist (Rear-Left Flank, Stepped `+0.22 m`):** Positioned port-aft (`X = -0.82 m`, `Z = -0.18 m`, angled `12°` inward) on a raised perforated deck step so the Scientist looks cleanly over the Pilot's left shoulder through the panoramic port cheek window. Wrap-around port mission console features a dedicated **SCANsat / Biome Terrain Waterfall MFD**, planetary spectrometer trace screen, and glowing green/cyan science-locker status indicators.
   - **Seat 03 — Engineer (Rear-Right Flank, Stepped `+0.22 m`):** Positioned starboard-aft (`X = +0.82 m`, `Z = -0.18 m`, angled `12°` inward) looking over the Pilot's right shoulder. Wrap-around starboard systems console features a **Power Bus / RTG & Solar Schematic MFD**, **`ALR-37` Landing Leg Splay & Touchdown Contact Indicator**, thermal loop bars, propellant crossfeed switches, and a recessed physical row of pull-out white-collared **circuit breakers**.
2. **Instrument Deck, Lighting & SSPXr Interior Materials:**
   - **Main Glare-Shield & Glass Cockpit (`MAS`/`RPM` Look):** Sculpted dark charcoal powder-coated aluminum instrument binnacle (`#262A30`) housing **two large primary square Pilot MFDs** (left: artificial horizon navball + radar altitude tape + vertical/horizontal descent crosshairs; right: orbit / KER Stage Δv / fuel bar-graphs) plus a sleek central annunciator matrix of softly backlit amber/green/red legend tiles (`COMM OK`, `SAS`, `RCS`, `GEAR`, `CHUTES`, `LOW FUEL`, `BLACKOUT`).
   - **Tactile Switchgear:** Nertea/SSPXr signature banks of recessed backlit rocker switches, metallic flip-guard toggle switches (red/yellow striped metal guards on `STAGE`, `DECOUPLE`, `RCS ARM`), rotary dimmer knobs, and illuminated push-buttons.
   - **Overhead Panel & Cabin Architecture:** Curved overhead utility arch holding the main **circuit-breaker matrix**, exterior LED light toggles, cabin floodlight strips, and chunky yellow-anodized tubular **zero-G / rover-bump grab rails** bolted to dark machined structural ribs.
   - **Interior Finishes:** Quilted matte off-white acoustic fabric headliner panels (`#DCDCD7`) tucked between dark gunmetal frame arches, Velcro equipment patches on the sidewalls, ribbed dark rubber non-slip floor grating, and subtle ambient blue-white exterior skylight filtering through the angled windows contrasting against cozy warm-amber (`3200 K`) cabin footwell/panel backlighting.

### Wave 2 Visual Artist Prompt — Sheet 3
- **Target File:** `mods/OOPS_Parts/renders/mk3_lander/concept_03_iva_flight_deck.jpg`
- **Aspect Ratio:** `16:9` widescreen high-detail interior concept art & ergonomic diagram, title badge in upper corner: `OOPS AEROSPACE — MK3 LANDER CAN // 3-SEAT IVA FORWARD FLIGHT DECK`.
- **Prompt Brief:**
  > Ultra-detailed first-person / wide-angle cockpit interior concept art of the **OOPS Aerospace Mk3 Lander Can** (`3.75m`, 3-crew spacecraft IVA), matching the acclaimed interior craft of Nertea's **Near Future Spacecraft** and **Stockalike Station Parts Expansion Redux (SSPXr)** with `MAS`/`RPM` glass cockpit avionics. Photorealistic spacecraft interior lighting: warm amber panel backlighting (`3200K`) and crisp emerald-green/cyan glowing MFDs contrasting against bright salmon-orange Duna daylight streaming through the downward-canted panoramic touchdown windows.
  >
  > **Main Hero View (Left 72% of canvas — Wide-Angle View from Rear Center Looking Forward Across All 3 Stations):**
  > - **Center-Forward Low-Slung Pilot Seat:** Compact molded aerospace bucket seat with dark grey padded harness positioned low and forward right behind the sculpted matte-charcoal main console, looking downward through the wide 3-pane canted panoramic windshield and twin lower chin landing windows (showing rusty Duna terrain outside!). Twin hand controllers visible: left translational RCS T-handle, right rotational joystick.
  > - **Dual Glass MFDs & Tactile Switch Banks:** Two crisp recessed square glass MFD screens showing a clean KSP-style navball artificial horizon, radar altimeter tape, and propellant/Δv bar-graphs, flanked by rows of backlit rocker switches, guarded red/yellow flip toggles, rotary knobs, and softly glowing green/amber annunciator warning tiles (`COMM OK`, `SAS`, `RCS`, `GEAR`).
  > - **Flanking Stepped Rear Stations:** Slightly elevated (`+22 cm`) on the left sits the **Scientist Station** with a wrap-around terrain-map & spectrometer MFD console; elevated on the right sits the **Engineer Station** with a power-bus schematic screen, landing-leg stance display, and rows of white-ringed physical circuit breakers.
  > - **Overhead & Cabin Trim:** Curved overhead circuit-breaker panel with hinged switch guards, chunky yellow-anodized tubular grab rails mounted along dark gunmetal structural ribs, quilted off-white padded acoustic headliners with Velcro strips, and ribbed dark rubber floor grating. (Optional subtle silhouette or seated back-of-head/shoulders of a helmetless Kerbal pilot in a dark-grey/white flight suit at the center seat for true scale without blocking the instruments.)
  >
  > **Right Sidebar (28% of canvas — Two Clean Stacked Technical Insets):**
  > - **Top Inset (`TOP-DOWN 3-SEAT ERGONOMIC PLAN`):** Crisp architectural floorplan showing `PILOT (FWD CENTER)`, `SCIENTIST (PORT STEPPED)`, `ENGINEER (STBD STEPPED)`, `2.5m TOP HATCH`, and downward window sightline cones.
  > - **Bottom Inset (`PILOT MFD & ANNUNCIATOR CLOSE-UP`):** Sharp close-up of the Pilot's dual glass MFD bezel, backlit rocker switches, and glowing green/amber caution lights.
  >
  > Crisp industrial design realism, zero messy sci-fi clutter, completely legible panel markings.

---

## 6. Domain 4 — Sheet 4: IVA Aft/Side Utility Bulkhead & OOPS Career Easter Eggs

### Architectural Design (Lived-In Expedition Cabin + Authentic OOPS Hardcore Lore)
Looking aft and toward the port/starboard cabin walls inside the `Mk3 Lander Can` — capturing the cozy, tightly packed, lived-in realism of `SSPXr` / ISS / Apollo crew quarters infused with unmistakable **OOPS Hardcore Career** personality.

1. **Core Functional Utility Hardware (Aft & Side Bulkheads):**
   - **Central Aft Circular Crew Hatch (`FreeIva`-ready):** ReStock/SSPXr circular pressure hatch with heavy cam-lock wheel, yellow/black perimeter latch markers, recessed foot-holds, and overhead circular zenith docking tunnel hatch framing the ceiling.
   - **Port Bulkhead — EVA Suit & Helmet Locker:** Recessed aluminum-framed bay with elastic retention straps securing `3` folded white/orange ReStock EVA suits, latched bubble helmets clipped onto cushioned helmet-drying spigots (with a tiny smudge of red Duna dust on the stowed EVA boots below), spare tether carabiners, and analog suit-oxygen pressure dials.
   - **Starboard Bulkhead — Bolted `Snacks` Dispenser & `Soil` Gauge:** Brushed-steel industrial food dispenser bolted directly into a rack bay with stacked color-coded foil ration pouches behind a transparent spring-gate (`SNACKS` stenciled on the housing, counter reading `300 / 300`), mounted directly beside a backlit bar-graph & analog needle **`SOIL` life-support recycling gauge** (authentic `Snacks` mod lore matching `Hestia 1`).
   - **Starboard Mid — Magnetic Tool Board & Pressurized Sample Drawer:** Perforated brushed-aluminum shadow-board holding magnetized/Velcro-tethered hex drivers, torque wrench, calipers, silver Kapton tape roll, and EVA patch kit directly above a heavy stainless-steel latched **Core Sample Drawer** (`GEOLOGY SAMPLES — SEALED`).
2. **Curated OOPS Hardcore Career Inside Jokes (All 8 Featured Clearly):**
   - **Egg 1 — Yellow Sticky Note (console edge):** Hand-written black marker: **`"NO REVERTS — CHECK STAGING"`**
   - **Egg 2 — Neon-Green Sticky Note (near fuel/Δv panel):** **`"CHECK KER Δv BEFORE BURN"`**
   - **Egg 3 — Pale-Blue Sticky Note (near comms/autopilot cluster):** **`"IF IN DOUBT: hand_over()"`**
   - **Egg 4 — Acrylic Guarded Warning Box (bolted over a glowing green toggle):** Bold red-and-white industrial stencil on a hinged clear plastic safety cover: **`"DO NOT TOUCH MECHJEB"`** *(with tiny taped footnote below: `"Duna: targeted=False"`)*
   - **Egg 5 — Bolted Specimen Jar on Science Rack:** Clear latched geology jar half-full of rusty orange-red Duna dirt with a crooked strip of masking tape written in Sharpie: **`"DUNA SOIL — NOT SNACKS (Ares 3)"`**
   - **Egg 6 — Taped Polaroid Trio (clipped beside the aft hatch rail):** Three crisp miniature Polaroid prints taped up by the crew:
     - `Hestia 1` space station gleaming over blue Kerbin
     - `Phoebe 3` lander firing its thruster mid-hop over mint-green Minmus flats
     - `Ares 3` probe standing tilted on a red Duna slope
   - **Egg 7 — Magnetized Zero-G Coffee Mug (clipped to the tool-rail gimbal):** Brushed-steel insulated space mug with spill-proof sip lid and bold screen-printed decal: **`"CapCom Approved"`**
   - **Egg 8 — Duct-Taped Laminated Checklist (taped right onto the hatch frame):** White card held down by criss-crossed silver tape headed **`"WAIT FOR COMMS"`** with crisp checked boxes: `[x] Chutes Armed`, `[x] Crossfeed OFF`, `[x] Solar Stowed`.

### Wave 2 Visual Artist Prompt — Sheet 4
- **Target File:** `mods/OOPS_Parts/renders/mk3_lander/concept_04_iva_bulkhead_eggs.jpg`
- **Aspect Ratio:** `16:9` widescreen lived-in spacecraft IVA utility wall & Easter-egg showcase, header bar: `OOPS AEROSPACE — MK3 LANDER CAN // AFT UTILITY BULKHEAD & OOPS CAREER EASTER EGGS`.
- **Prompt Brief:**
  > Ultra-detailed photorealistic spacecraft interior concept art matching Nertea's **SSPXr** / **Near Future Props** aesthetic, showing the **aft and side utility bulkheads** inside the `3.75m` **OOPS Aerospace Mk3 Lander Can** (warm cozy 3200K cabin LEDs, quilted off-white acoustic liners, dark gunmetal structural frames, yellow grab rails, brushed aluminum racks, rich lived-in details).
  >
  > **Upper/Left Main Scene (65% of canvas — Wide Cabin View Looking Aft):**
  > - **Center Aft Bulkhead:** ReStock/SSPXr circular pressure hatch with mechanical cam wheel, yellow/black caution trim, and zero-G grab handles.
  > - **Left (Port) Wall:** Recessed EVA suit & helmet rack with folded white/orange space suits strapped behind bungee cords, bubble helmets docked on drying spigots, and red Duna dust on stowed EVA boots.
  > - **Right (Starboard) Wall:** Bolted brushed-steel **`SNACKS`** ration pouch dispenser (`300/300`) beside a backlit analog **`SOIL`** life-support recycling gauge; below it a magnetic aluminum tool shadow-board (wrenches, calipers, silver Kapton tape) and a heavy latched stainless **Sealed Sample Drawer**.
  > - Several subtle Easter eggs visible in situ on the rails, rack, and hatch jamb.
  >
  > **Right & Bottom Detail Callout Strip (35% of canvas — 6 Crisp, High-Legibility Macro Vignettes of OOPS Career Inside Jokes — EVERY WORD SPELLED EXACTLY AS WRITTEN):**
  > 1. **Sticky Note Trio:** Three colorful hand-written sticky notes stuck to dark console aluminum reading exactly: **`NO REVERTS — CHECK STAGING`**, **`CHECK KER Δv BEFORE BURN`**, and **`IF IN DOUBT: hand_over()`**.
  > 2. **Guarded Safety Switch:** A hinged clear acrylic box bolted over a glowing green switch with bold red/white engraved label reading **`DO NOT TOUCH MECHJEB`**.
  > 3. **Duna Soil Jar:** Sealed clear specimen jar full of rusty-orange Martian/Duna dirt with a masking-tape Sharpie label reading **`DUNA SOIL — NOT SNACKS (Ares 3)`**.
  > 4. **Taped Polaroid Trio:** Three small Polaroid photos taped with Kapton tape to a bulkhead rail showing (a) an orbital space station labeled `Hestia 1`, (b) a lander hovering over mint-green Minmus flats, and (c) a tiny probe perched on red Duna rocks.
  > 5. **Space Coffee Mug:** Brushed stainless zero-G travel mug clamped in a magnetic holder with clean printed text **`CapCom Approved`**.
  > 6. **Duct-Taped Checklist:** Laminated white checklist card held by silver duct tape titled **`WAIT FOR COMMS`** with checked boxes `[✓] Chutes Armed`, `[✓] Crossfeed OFF`, `[✓] Solar Stowed`.
  >
  > Sharp, ultra-legible typography on every note and label; grounded aerospace hardware realism matching Sheet 3.

---

## 7. Domain 5 — Sheet 5: `B9PartSwitch` Finishes & Whole-Vehicle Duna Hero Mockups

### Architectural Design (`Finish` Swaps + Full Duna Campaign Context)
1. **3 Orthogonal Exterior Finishes (Matching `ALR-37` & `RHF-37` `Deferred` PBR Standards):**
   - **`ReStock White` (Default):** Matte aerospace off-white thermal composite (`#E5E6E3`, Smoothness `55–70`), dark charcoal frame ribs (`#353940`), satin `7075` aluminum docking collars, crisp amber/black caution stencils — blends seamlessly with ReStock tanks, `NearFutureSpacecraft`, and white `RHF-37` fairings.
   - **`Dark Thermal` (`ALR-37` / `RHF-37` Match):** Matte charcoal ceramic TPS exterior (`#25282D`, Smoothness `28–45`) with subtle dark thermal tile seams on the faceted shoulders, hard-anodized dark titanium mullions with crisp silver edge-burnishing, high-contrast white technical stencils, and glowing amber/white recessed LEDs — built to stack seamlessly with `Dark Thermal` `ALR-37 'Intrepid'` legs and `RHF-37 'Saltie'` fairings!
   - **`Gold MLI / Bare Metal`:** Brushed `7075-T6` satin bare aluminum panels (`Smoothness 115–145`) accented with faceted, crinkled specular gold Kapton MLI foil pads (`Smoothness 185–220`) and titanium bolt flanges — authentic deep-space expedition metalwork.
2. **Whole-Vehicle Duna Hero Contexts (Proving Both Roles on Target Planet):**
   - **Hero Scene A — Crewed `3.75 m` Duna Expedition Lander on `ALR-37 'Intrepid'` Legs:**
     - Stacked `3.75 m` crewed lander sitting on dusty rusty-ochre Duna highland terrain under a pale salmon-butterscotch atmosphere with the large cratered grey moon **Ike** hanging low on the horizon.
     - Topped by our **`Mk3 Lander Can`** (`Lander` mode, `ReStock White` finish with subtle red regolith dust on the lower skirt), side instrument locker swung open exposing glowing science bays, fold-out EVA porch + ladder deployed, mounted atop a compact `3.75 m` ReStock descent propellant tank wrapped by **`ALR-37 'Intrepid'` 4-leg articulated tripod-braced landing legs** splayed at a wide `55°` stance with dusty `Heavy Twin-Web` footpads. Two Kerbals in white/orange ReStock EVA suits stand nearby inspecting a rock sample and planting an OOPS flag.
   - **Hero Scene B — 6-Wheel Pressurized Duna Expedition Rover + Roof Coaxial Scout Drone:**
     - Our **`Mk3 Lander Can`** in **`Rover` mode** (`ReStock White` cab + `Dark Thermal` belly skid & wheel arches) cruising across sunlit wind-rippled rusty-red Duna dunes and scattered basalt boulders, kicking up subtle trails of fine ochre dust.
     - Forward downward-canted NASA-SEV panoramic cockpit glowing softly from within (silhouettes of the 3-Kerbal crew visible inside!) with twin bright LED headlights sweeping the dust ahead; bolted cleanly behind its flat `2.5 m` rear bulkhead is a matching `2.5 m` pressurized mobile lab/battery-RTG aft module riding on a unified **6-wheel articulated rocker-bogie suspension chassis** (`3` pairs of wide metallic-mesh rover wheels).
     - Perched atop the **`Mk3 Lander Can`'s flat `2.5 m` roof drone-dock pad** (or hovering `2 m` above it with twin spinning blurred carbon-fiber counter-rotating rotors!) is a sleek **compact coaxial electric Duna scout drone** (Ingenuity/Dragonfly-inspired twin-rotor aerial scout with gold MLI avionics pod, gimbal camera belly, and top solar cap).

### Wave 2 Visual Artist Prompt — Sheet 5
- **Target File:** `mods/OOPS_Parts/renders/mk3_lander/concept_05_finishes_duna_heroes.jpg`
- **Aspect Ratio:** `16:9` widescreen flagship presentation poster & finish matrix, clean subtle top title banner: `OOPS AEROSPACE — MK3 LANDER CAN // B9PARTSWITCH FINISHES & DUNA EXPEDITION HEROES`.
- **Prompt Brief:**
  > Flagship photorealistic aerospace concept presentation sheet combining a 3-finish material bar across the top 34% with two breathtaking wide cinematic Duna surface hero scenes side-by-side across the bottom 66%. All depictions show the exact same **OOPS Aerospace Mk3 Lander Can** (`3.75m`, faceted octagonal 3-crew cabin with downward-canted 3-pane panoramic windshield + twin lower chin windows + flush corner quad RCS, ReStock/Near Future Spacecraft quality).
  >
  > **Top Strip (34% height — 3 Studio Turntable Finishes Side-by-Side on Neutral Mid-Grey Backdrop):**
  > 1. **`RESTOCK WHITE` (Default):** Matte off-white aerospace composite panels, dark charcoal frame ribs, satin aluminum collars, amber/black caution stencils.
  > 2. **`DARK THERMAL` (`ALR-37` / `RHF-37` Match):** Matte charcoal hexagonal/paneled ceramic TPS exterior, dark anodized titanium mullions with crisp silver chamfer edge wear, high-contrast white stencils, warm glowing windows.
  > 3. **`GOLD MLI / BARE METAL`:** Brushed satin bare aluminum structural skin accented with crinkled specular gold Kapton MLI foil blankets and raw titanium bolt rings.
  >
  > **Bottom Left Cinematic Scene (`DUNA CREWED LANDER — 3.75m ON ALR-37 LEGS`):** Golden-hour rusty-ochre Duna plains beneath a dusty salmon-butterscotch sky with the huge grey cratered moon Ike hanging low on the horizon. A full `3.75m` crewed Duna lander stands proudly on **4 wide-splayed tripod-braced articulated titanium landing legs (`ALR-37` style with wide circular twin-web footpads dusty with ochre regolith)** wrapped around a compact `3.75m` descent tank, topped by the `Mk3 Lander Can` (`ReStock White`, one curved side instrument bay open showing glowing science equipment, fold-out EVA porch and ladder deployed). Two small expressive KSP Kerbals in crisp white-and-orange bubble-helmet EVA suits walk near the footpad taking a soil sample.
  >
  > **Bottom Right Cinematic Scene (`DUNA 6-WHEEL EXPEDITION ROVER + COAXIAL SCOUT DRONE`):** Sunlit wind-rippled red Duna dunes and rocky ridge. The `Mk3 Lander Can` in **`Rover` mode** (sloped NASA-SEV panoramic nose with glowing warm interior and 3 tiny Kerbal silhouettes visible through the glass, bright LED forward headlamps, dark chassis rails) drives steadily forward bolted ahead of a matching `2.5m` cylindrical rear mobile-lab/RTG power module on a rugged **6-wheel articulated rocker-bogie suspension** with metallic mesh wheels kicking up fine ochre dust. Lifting off just above the rover's yellow-marked **`2.5m` roof drone-dock pad** is a sleek **compact coaxial electric Duna scout drone** with counter-rotating twin blurred carbon-fiber rotors, tiny solar cap, gold-foil body, and underside camera gimbal.
  >
  > Cinema-grade atmospheric lighting, accurate spaceflight weathering (dry red regolith dust on tires/footpads, zero orange rust), crisp legible labels (`RESTOCK WHITE`, `DARK THERMAL`, `GOLD MLI / BARE METAL`, `DUNA LANDER + ALR-37`, `DUNA EXPEDITION ROVER + COAXIAL DRONE`).

---

## 8. Phase 0 -> Phase 1 Handoff & Output Paths

When all 5 Wave 2 visual artists deliver their renders into `mods/OOPS_Parts/renders/mk3_lander/`:

| Sheet | Render File | Primary Phase 1–3 Blender & KSP Engineering Lock |
|---|---|---|
| **1** | `renders/mk3_lander/concept_01_chassis_variants.jpg` | Locks `3.75 m -> 2.5 m` outer mold line, `2.15 m` height, `node_stack_*` planes, and `B9PartSwitch` `ChassisMode` meshes/colliders |
| **2** | `renders/mk3_lander/concept_02_microhardware_bays.jpg` | Locks twin `ModuleCargoBay` door hinge arcs, EVA porch kinematics, `16`-jet `ModuleRCSFX` nozzle vectors, LED pods, and roof pad |
| **3** | `renders/mk3_lander/concept_03_iva_flight_deck.jpg` | Locks `InternalSeat` coordinates (`Pilot`, `Scientist`, `Engineer`), window cutout alignment with exterior mesh, and `NearFutureProps`/`MAS` console layout |
| **4** | `renders/mk3_lander/concept_04_iva_bulkhead_eggs.jpg` | Locks aft `FreeIva` hatch clearance, `Snacks`/`Soil` rack props, and custom OOPS decal atlas textures for the 8 career Easter eggs |
| **5** | `renders/mk3_lander/concept_05_finishes_duna_heroes.jpg` | Locks `Deferred` PBR shader roughness/smoothness targets across all 3 `Finish` variants + visual fit check with `ALR-37` legs and Duna rover stack |
