# ALR v2 (`0.625 m` – `5.00 m`) — Detailed Architecture, Mechanics & Kinematics Specification

Authoritative kinematic & mechanical contract for all 6 sizes of the rebooted OOPS Aerospace `ALR` v2 Landing Leg Family. Pair with [ref/ground_truth.md](ref/ground_truth.md) (measured ReStock `LT-05`/`LT-1`/`LT-2` shader `_Shininess = 0.05`, albedo/smoothness tables, Blender->Unity coordinate laws) and the concept renders in `renders/alr{06,12,18,25,37,50}/` (mirrored in `scratch/alr_v2_concepts/`).

---

## 1. Global Family Invariants

1. **VAB Default State & Action Group:**
   - Every part spawns **Deployed (`100%`) by default** in the VAB and renders **Deployed** in the VAB part-picker icon so engine nozzle clearance and stance width are immediately visible on placement.
   - Bound to `Gear` (`defaultActionGroup = Gear`) with `ModuleAnimateGeneric` (`allowDeployLimit = true`) toggling cleanly between Deployed and Stowed for fairing clearance checks.
2. **8-Transform Shared `3 / 4 / 6` Leg Count (`B9PartSwitch` `LegCount`):**
   - Instantiate ONLY **8** leg transform roots at `[0°, 60°, 90°, 120°, 180°, 240°, 270°, 300°]`:
     - `3 Legs`: `0°, 120°, 240°` *(Default on `ALR-06`)*
     - `4 Legs`: `0°, 90°, 180°, 270°` *(Default on `ALR-12` through `ALR-50`)*
     - `6 Legs`: `0°, 60°, 120°, 180°, 240°, 300°`
   - Cuts leg geometry, animation curves, and `.mu` size by `38%` vs v1's 13-copy brute force (`~1–2 MB` target vs v1's `20–32 MB`).
3. **Bespoke Footpad per Size (Zero 4-Way Generic Switcher):**
   - Each size has ONE tailor-made footpad engineered to match its leg silhouette and stowage envelope (`4×` UV texel density vs v1).
   - **Outward-Stowed Foot Law (`ALR-06`, `ALR-12`, `ALR-18`, `ALR-37`):** When folded straight up vertical (`0°`), footpads pivot `~90°` **outward** (ribbed/spoked top face facing outward away from the tank, dark sole facing inward parallel to the tank skin — matching `alr12_stowed.jpg`) so the legs tuck as tight inward as possible.
   - **Concept Art Caveat (CRITICAL for Blender Phase 1):** The stowed 2D concept renders (especially `alr18_stowed.jpg` and `alr37_stowed.jpg`) do **not** have the stowed feet quite right (footpad shape/rotation drift from 2D image editing). Always treat each size's **`Deployed` concept render (`alrXX_deployed.jpg`) as the 1:1 authoritative footpad geometry**, and rotate that exact deployed 3D footpad mesh rigidly outward `~90°` in Blender `kinematics.py`.
   - **Unpainted Footpad Law (`ALR-06`–`ALR-37`):** Even in `Restock White`, footpads remain unpainted industrial `Slate Gunmetal` (`#5A5E64`) + matte dark charcoal (`#34383E`) treads. Only `ALR-50` blends its white-and-charcoal blade directly into an oblique matte-charcoal flat contact sole.
4. **4 ReStock-Calibrated `Concept E` Finishes (`B9PartSwitch` `Finish` — Zero Blinding Silver, Zero Gold Kapton):**
   - `Slate Gunmetal` *(default on `06/12/18`)*: ReStock `LT-1`/`LT-2` match (`RGB ~100–112`, Smoothness `95–127`, muted cool light-grey bands `RGB ~138–150` / Smooth `67–72`).
   - `Restock White` *(default on `25/37/50`)*: Warm ceramic off-white (`RGB ~189–197`, Smoothness `46–56`) on tanks/collars/shrouds/box-beams + `Slate Gunmetal` mechanisms & unpainted feet.
   - `Matte Thermal`: Matte charcoal TPS (`RGB ~46–56`, Smoothness `28–42`) + muted satin dark titanium mechanisms (`RGB ~108–124`, Smoothness `90–120`).
   - `Satin Titanium`: Low-gloss brushed raw `7075-T6`/`Ti-6Al-4V` (`RGB ~152–168`, Smoothness `105–135`, zero glare bloom) + dark slate brackets (`RGB ~72–80`).
   - Shader law: `KSP/Bumped Specular`, `_SpecColor = (0.50, 0.50, 0.50, 1.0)`, `_Shininess = 0.05–0.12`, real Cycles AO + baked `_NRM.png` (`t_bump.type = True`).
5. **Structural Split & Integrated Aft Tank Modules (`25/37/50`):**
   - `06`: Rimless bottom-edge mounting lugs (`Y ≈ 0`, zero circular collar shroud).
   - `12`, `18`: Low-profile stack-seam wrap-collars (`Y ≈ 0`, `Slim Flange` / `Compact Rimless` toggle).
   - `25`, `37`, `50`: Self-contained **Integrated Aft Propellant Tank + Multi-Diameter Engine Mount Plate + Recessed Landing Bays**:
     - `B9PartSwitch` `FuelType`: `LFO` (default), `LiquidFuel`, `Monopropellant`, `Structural` (empty).
     - `B9PartSwitch` `EngineMount` (pure node patterns + recessed dark thermal bulkhead plate, NO built-in staging decoupler to avoid KER/MechJeb stage misreads, plus a bottom center interstage attach node):
       - `ALR-25` (`2.50 m`): `1x` center (`2.5/1.875/1.25 m`, default), `2x` (`1.25 m`), `3x` (`1.25 m`), `4x` (`1.25 m` / `0.625 m`).
       - `ALR-37` (`3.75 m`): `1x` center (`3.75/2.5 m`, default), `3x` (`1.875 m`), `4x` (`1.25/1.875 m`), `5x` (`1+4` `1.25 m`), `7x` (`1+6` `1.25 m`).
       - `ALR-50` (`5.00 m`): `1x` center (`5.0/3.75/2.5 m`, default), `4x` (`1.875/2.5 m`), `5x` (`1+4` `1.875 m` or `2.5 m`-bell cluster), `7x` (`1+6` `1.25/1.875 m`), `9x` (`1+8` `1.25 m`), `13x` (`1+4+8` or `1+6+6` `1.25 m`). All circle-packing coordinates validated non-overlapping in `kinematics.py`.
6. **4-Area Modular CAD Decomposition + 1-Leg-at-a-Time End-to-End Rollout:**
   - Each size locks ONE pure-Python `kinematics.py` + `test_kinematics.py` (`0` collisions, `0` coplanar overlaps, `>= 2.0 mm` clearances, `0` below-collar stow overhang) first, then builds 4 focused hard-surface geometry modules (`collar.py`, `primary_leg.py`, `actuator.py`, `footpad.py`) merged through ONE unified `builder.py` + `materials_pbr.py` + `export_mu.py` onto a single `2048×2048` atlas.
   - Each leg goes **end-to-end into live KSP** (Phase 1 Blockout/GIF -> Phase 2 ReStock PBR Parity -> Phase 3 UV Bake/`.mu` Round-Trip -> Live KSP VAB & flight verification) before starting the next size.

---

## 2. Per-Size Mechanics & Exact Animation Timelines

### 1. `ALR-06 'Surveyor'` (`0.625 m`, `oops-alr-0625`) — Minimalist NASA Phoenix Micro-Probe Tripod
- **References:** `renders/alr06/alr06_deployed.jpg`, `renders/alr06/alr06_stowed.jpg`, `ref/phoenix/phoenix_4_pia2274.jpg`
- **Structural Class:** Featherweight rimless bottom-edge lugs (`no circular collar ring`), skinny uniform `Slate Gunmetal` bare telescoping upper tubes (`~24–28 mm`, zero silver ring, zero coil springs, zero bellows), thin muted titanium inner piston rods (`~14–16 mm`), slender inverted-tripod V-brace struts (`~12–14 mm`), tiny shallow spun circular Phoenix micro-dish feet (`~60–75 mm`). Default `3` legs (`3/4/6`), `0.04 t`, `12 m/s`, `landing`.
- **Kinematic Linkage & Keyframe Timeline (Single Continuous Smooth Fold — `0%` Stowed <-> `100%` Deployed; VAB spawns Deployed):**
  - **Stowed (`0%`):** All 3/4/6 legs retracted short and folded straight up vertical (`0°`) flush against the bare `0.625 m` hull from their bottom-edge rimless lugs (zero phantom upper tank latches, zero protrusion below `Z = 0` so `Ant`/`Spark` bells stay 100% clear). Tiny circular Phoenix micro-dishes pivoted `90°` **outward** (dished metal top outward, thin charcoal sole inward) so the slender tubes tuck tight against the cylinder.
  - **Deploy Sweep (`0% -> 100%`):** Upper tubes pivot smoothly outward/downward from the bottom-edge hinge pins to `~48°` nominal stance (`Deploy Limit` scales steep-to-wide `~32°–60°`), lower titanium inner rods telescope outward, and slim V-braces unfold into rigid tripod triangulation. Miniature spherical ball-joint ankles counter-rotate continuously across `50%..100%` to keep all micro-dish feet dead horizontal (`-Z` ground normal).

---

### 2. `ALR-12 'Viking'` (`1.25 m`, `oops-alr-125`) — Refined Mid-Weight Phoenix / Viking Tripod
- **References:** `renders/alr12/alr12_deployed.jpg`, `renders/alr12/alr12_stowed.jpg`
- **Structural Class:** Low-profile ribbed `Slate Gunmetal` wrap-collar (`Slim Flange` / `Compact Rimless`) + fixed bolted upward wall clevis plates hugging `R = 0.625 m`; refined `~96–100 mm` `Slate Gunmetal` shock barrels with muted cool light-grey mid-band and **clean outer/front faces (zero rigid front line)**; compact 5-pleat matte charcoal rubber dust boots over `~54 mm` muted titanium lower sliding shafts; **curved flexible dark braided hydraulic hose loop routed along the back/underside flank** with steel crimp fittings; lean paired telescoping tubular wishbone braces (`~34 mm` sleeve / `~22 mm` rod) with machined Heim rod-ends; symmetrical `~260 mm` 8-spoke circular dish footpads with segmented charcoal rubber tread rims and captive spherical titanium ankles. Default `4` legs (`3/4/6`), `~1.45 m` reach (clears `Terrier`/`Cheetah`), `0.16 t`, `12 m/s`, `landing`.
- **Kinematic Linkage & Keyframe Timeline (Single Continuous Triangle-Linkage Fold — `0%` Stowed <-> `100%` Deployed; VAB spawns Deployed):**
  - **Stowed (`0%`):** Strictly **zero geometry below `Z = -0.045 m`** (`Terrier` nozzle 100% clear). Main barrels stay hinged on the fixed upper bolted wall clevises and fold straight vertical (`0°`) parallel to the `1.25 m` tank; dust boots compress; rear braided hose tucks cleanly in the inner flank gap; telescoping wishbone braces retract cleanly upward from the bottom collar lugs to the mid-barrel clamp; 8-spoke circular dish footpads pivot `90°` **outward** (spoked top face outward, charcoal sole inward).
  - **Deploy Sweep (`0% -> 50%` Steep `~30°` -> `75%` Nominal `~45°` -> `100%` Wide `~60°`):** Main barrels swing downward/outward around the fixed upper wall clevis pins while inner titanium rods and paired telescoping wishbones extend synchronously (maintaining `>= 30 mm` rod-in-sleeve engagement at full extension and `>= 5 mm` bottom-out margin when retracted). Spherical ankles counter-rotate continuously across `50%..100%` so footpads stay dead horizontal across the full `Deploy Limit` range.

---

### 3. `ALR-18 'Phoenix'` (`1.875 m`, `oops-alr-1875`) — CNC-Milled Cantilever Arm + 2-Phase Disconnecting Bellows Strut
- **References:** `renders/alr18/alr18_deployed.jpg`, `renders/alr18/alr18_stowed.jpg`
- **Structural Class:** Heavy ribbed `Slate Gunmetal` wrap-collar (`Slim Flange` / `Compact Rimless`) carrying 4 low-profile **quick-release receiver sockets** on the bottom rim + deep gusseted bolted upper wall trunnion housings; chunky CNC-milled lightening-pocket primary cantilever arm (`~180 mm` wide, muted light-grey band); **ONE single oversized lower hydraulic shock strut** (`~115 mm` barrel + pleated charcoal rubber bellows + curved flexible dark braided hydraulic hose — zero twin V-rods); bespoke symmetrical `~420 mm` unpainted `Slate Gunmetal` beveled octagonal footpads with pleated charcoal ankle dust boots and waffle soles. Default `4` legs (`3/4/6`), `0.34 t`, `14 m/s`, `advLanding`.
- **Kinematic Linkage & Keyframe Timeline (2-Phase Bottom-Unlatch & Upward Flip — Retract `100% -> 0%`, Deploy plays `0% -> 100%`; VAB spawns Deployed):**
  - **Deployed (`100%`):** CNC-milled cantilever arms extend outward/downward from the upper gusseted wall trunnions; the single heavy lower bellows shock strut spans rigidly from its latched bottom collar receiver socket up to the mid-arm underside clevis; beveled octagonal footpads sit dead horizontal clearing `Cheetah`/`Poodle`-class bells.
  - **Phase 1 — Unlatch & Tuck Strut Against Arm Underside (`100% -> 60%`):** The lower end of the bellows shock strut unlocks and disconnects cleanly from the bottom collar receiver socket (leaving the collar socket visibly empty), telescopes short (`~45%` arm length), and pivots smoothly flat against the **underside spine** of the CNC-milled cantilever arm (braided hose flexing cleanly along the flank).
  - **Phase 2 — Flip Unified Leg `~135°` Straight Upward (`60% -> 0%`):** The entire cantilever arm + tucked-flat bellows strut rotates `~135°` straight upward (`0°` dead vertical) tight against the `1.875 m` tank wall. **Exact 3D rigid-body consequence:** flipping the arm upward turns its former top face inward against the tank and flips its former underside **OUTWARD** — so the compact retracted bellows cylinder & free unlatched lower clevis eye ride cleanly flat on the **outer front spine** of the stowed arm! Simultaneously, the octagonal footpad pivots `90°` **outward** (beveled top face outward, dark waffle sole inward tight against the upper hull) so the arm tucks close to the tank with `0` hardware below the bottom wrap-collar.

---

### 4. `ALR-25 'Insight'` (`2.50 m`, `oops-alr-250`) — Integrated Aft Tank + Aero-Shrouded Clamshell (`ALR-18` Skeleton)
- **References:** `renders/alr25/alr25_deployed.jpg`, `renders/alr25/alr25_stowed.jpg`
- **Structural Class:** Self-contained integrated `2.50 m` aft propellant tank (`LFO/LF/MP/Structural`, `1x/2x/3x/4x` engine mount plate, `0` built-in decoupler) with 4 full-height vertical recessed leg bays molded directly into the tank sidewall; `ALR-18`-heritage `Slate Gunmetal` CNC-milled cantilever arm skeleton + single lower pleated-bellows hydraulic shock strut & braided hose; sculpted ReStock ceramic-white (`#C2C4C2`) aerodynamic clamshell outer fairing panel bolted directly to the outer cantilever spine (matte charcoal thermal lips & recessed bay lining); bespoke unpainted `Slate Gunmetal` **curved-lip elongated skid-shoe footpads** with gusseted clevis ankles and dark charcoal waffle soles (zero white paint on feet). Default `4` legs (`3/4/6`), `14 m/s`, `advLanding`.
- **Kinematic Linkage & Keyframe Timeline (2-Phase Bottom-Unlatch & Flush Bay Closure — Retract `100% -> 0%`, Deploy plays `0% -> 100%`; VAB spawns Deployed):**
  - **Deployed (`100%`):** Aero clamshell pods + internal milled cantilever arms swing outward from high recessed upper bay hinges; single heavy lower bellows shock struts lock into the bottom tank-rim receiver sockets; curved-lip `Slate Gunmetal` skid-shoes level dead horizontal clearing `Poodle`/`Skipper`/cluster bells cleanly.
  - **Phase 1 — Unlatch & Fold Strut Inside Clamshell Cavity (`100% -> 60%`):** Each lower bellows shock strut disconnects from its bottom tank-rim receiver socket, telescopes completely short, and folds flat flush against the underside of the milled cantilever arm inside the hollow inner cavity behind the ceramic-white clamshell fairing.
  - **Phase 2 — Clamshell Closes Flush Into Vertical Tank Bay (`60% -> 0%`):** The unified clamshell fairing + cantilever arm + tucked strut swings cleanly closed into its vertical recessed bay along the `2.50 m` integrated aft tank wall (sealing flush like a contoured aerodynamic blister), nesting the curved-lip `Slate Gunmetal` skid-shoe cleanly at the bay mouth with `0` hardware below the bottom engine-mount adapter rim.

---

### 5. `ALR-37 'Intrepid'` (`3.75 m`, `oops-alr-375`) — Integrated Aft Tank + Heavy Concept D Monolithic Box-Beams
- **References:** `renders/alr37/alr37_deployed.jpg`, `renders/alr37/alr37_stowed.jpg`
- **Structural Class:** Self-contained integrated `3.75 m` aft booster propellant tank (`LFO/LF/MP/Structural`, `1x/3x/4x/5x/7x` engine mount plate) with heavy ribbed `Slate Gunmetal` wrap-collar, beefy lower hinge pivot yokes, and **flush recessed upper hydraulic pusher pockets** molded into the tank wall (zero external protruding wall brackets); 4 closed monolithic tapered beveled ceramic-white Concept D box-beam legs (`~420 mm` root, recessed inner structural web pockets, matte charcoal thermal lower spine & tip cuff); single stepped two-stage central telescoping hydraulic pusher actuator per leg; bespoke unpainted `Slate Gunmetal` **slim elongated chamfered-corner rectangular (`~1.4:1`) ski-plate footpads with 8 slender radial gusset ribs around a compact central pedestal, slim 45° beveled rim, thin dark notched sole, and symmetrical circular 4-ring conical charcoal rubber ankle bellows** (identical 3D footpad mesh in deployed & stowed). Default `4` legs (`3/4/6`), `15 m/s`, `heavyLanding`.
- **Kinematic Linkage & Keyframe Timeline (Single Continuous Flush Upward Fold — Retract `100% -> 0%`, Deploy plays `0% -> 100%`; VAB spawns Deployed):**
  - **Deployed (`100%`):** Monolithic box-beam legs extend straight out/down at a commanding `~45–50°` stance off the lower pivot yokes, braced by the extended stepped two-stage central hydraulic pushers anchored inside the upper recessed pockets; slim 8-ribbed `Slate Gunmetal` ski-plates sit dead horizontal with clear vertical clearance beneath a 5-engine booster cluster.
  - **Retract Sweep (`100% -> 0%`):** The stepped two-stage central hydraulic pusher retracts straight back inside its flush recessed upper wall pocket, pulling each monolithic box-beam leg dead-flat vertical (`0°`) flush against the `3.75 m` tank wall (zero outward bulge from any bracket; beam extends cleanly past the recessed pocket). Simultaneously, the exact deployed 8-ribbed `Slate Gunmetal` footpad + circular 4-ring conical bellows pivots `90°` **outward** flat parallel to the smooth upper white hull (spoked top deck outward, thin notched dark sole inward), leaving the entire 5-engine booster cluster 100% unobstructed below.

---

### 6. `ALR-50 'Altair'` (`5.00 m`, `oops-alr-500`) — Integrated Aft Tank + Futuristic SpaceX Starship Blade-Beams
- **References:** `renders/alr50/alr50_deployed.jpg`, `renders/alr50/alr50_stowed.jpg`
- **Structural Class:** Self-contained integrated `5.00 m` aft reusable orbital booster tank (`LFO/LF/MP/Structural`, high-density `1x/4x/5x/7x/9x/13x` engine mount plate across `1.25 m / 1.875 m / 2.5 m` bells, matching `AF-50` & `RHF-50`); flush seamless aft skirt with recessed dark hinge bays and **top-hinged flush upper actuator bay frames**; 4 monumental sculpted ceramic-white + matte dark charcoal carbon-TPS aerodynamic blade-beam legs (`~580 mm` root) terminating in **straight oblique-cut flat horizontal matte-charcoal thermal contact soles** (zero ankle joint, zero detached shoe, zero inward hook); shrouded heavy twin-stage telescoping hydraulic pusher cartridges mounted inside the top-hinged actuator frames. Default `4` legs (`3/4/6`), `16 m/s`, `heavyLanding` / `experimentalMotors`.
- **Kinematic Linkage & Keyframe Timeline (3-Stage SpaceX Sequenced Stow — Retract `100% -> 0%`, Deploy plays `0% -> 100%`; VAB spawns Deployed):**
  - **Deployed (`100%`):** Top-hinged actuator frames swung open from the upper wall pockets; shrouded twin-stage hydraulic pushers extended and locked into the mid-lower blade-beam saddle pockets; straight white-and-charcoal blade-beams planted at `~48°` so their oblique-cut flat horizontal charcoal soles sit dead flush on the ground clearing a 7-to-13-engine aft booster cluster cleanly.
  - **Stage 1 — Pusher Unlatch & Retract Into Frame (`100% -> 70%`):** Stepped telescoping hydraulic pusher struts disconnect from the blade-beam saddle pockets and telescope completely back inside their upper shrouded actuator housing frames.
  - **Stage 2 — Top-Hinged Frame Closes Flush (`70% -> 45%`):** Each shrouded actuator frame pivots cleanly inward around its **horizontal top hinge**, sealing dead flush inside its recessed upper `5.00 m` booster wall pocket.
  - **Stage 3 — Monolithic Blade-Beams Fold Up Covering Everything (`45% -> 0%`):** The 4 sculpted white-and-charcoal blade-beam legs swing dead-flush straight vertical (`0°`) against the `5.00 m` booster hull, **completely covering the closed actuator pockets underneath**. Their oblique-cut flat matte-charcoal ground soles align upward at `~45°` as razor-clean aerodynamic leading-edge nose ramps blending seamlessly into the fuselage, with zero hardware below the aft engine bay rim.
