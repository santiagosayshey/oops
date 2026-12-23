# OOPS Aerospace — Parachute Recovery System (`PRS` Series)
## Engineering Design, Stock-API Verification & Visual Specification (Phase 0/1 — Rev 3 Sleek Faceted Cartridge Profile)

**Target Mod Folder:** `GameData/OOPS_Parts/Parts/parachutes/` (auto-badged by `OOPS_PartBadges.dll` as `[Mod: OOPS Aerospace]`, sorted into `Utility -> Parachutes` via `VABOrganizer`, `0` `Misc`, `0%` duplication)  
**Plugin Extension:** `GameData/OOPS_Parts/Plugins/OOPS_Parts.dll` (`ModuleOOPSParachuteHousing` — procedural hinged hatch kinematics + `Deferred`-native 4-state micro-bezel status LED; plus 15-line `ModuleOOPSDragParachute : ModuleParachute` ground-only check on `PRS-BG1`/`PRS-BG2`; **zero** custom flight/drag physics overrides)  
**Naming Heritage:** **Global & Regional Winds** — katabatic braking gusts for runway Drag chutes (`Mistral`, `Tramontane`), high-altitude & desert winds for Drogues (`Sirocco`, `Chinook`), and steady trade/ocean winds for Mains (`Zephyr`, `Alize`, `Levante`, `Monsoon`)  
**Companion Audit:** [realchute_audit.md](realchute_audit.md) (full `persistent.sfs`, `.craft`, and repository retirement inventory)

---

## 1. Design Philosophy & Ultra-Slim Hardware Proportions

Retiring `RealChute` removes every dual-canopy pre-arm burn-off trap, `CheckStock()` kRPC remote error, silent `RealChuteForStock` ModuleManager overwrite, and proprietary preset/UI dependency — while delivering sleek, modern aerospace hardware proportioned cleanly for OOPS vehicles.

1. **Ultra-Slim Inline Wafers (`0.14–0.20 m` Tall):** Instead of chunky spacer drums, the three inline collars are machined as razor-slim aerospace adapter wafers (`0.14 m` on `0.625 m` `PRS-MI06`, `0.16 m` on `1.25 m` `PRS-DI12`, `0.20 m` on `1.25 m` `PRS-MI12`) that tuck seamlessly beneath a `1.25 m` / `0.625 m` Clamp-O-Tron docking port on command modules without distorting capsule nose silhouettes, while preserving a full `0.66 m` clear central `FreeIva` crew tunnel on both `1.25 m` units.
2. **Compact Faceted Aerospace Mortar Cartridges (`0.055–0.095 m` Thin):** Every radial chute is sculpted as a tight, razor-sleek faceted/beveled aerospace mortar cartridge (`55–95 mm` proud of the parent hull, `~35–40%` more compact than rounded stock pods) with CNC dark-titanium beveled end-caps, flush recessed fastener flanges, ultra-flush internal-pin twin clamshell doors (zero chunky external hinge blisters), a tightly form-fitted `~90%`-fill machined mortar dish, and a flush beveled micro-LED lens embedded in the forward titanium end-cap.
3. **Strictly Single-Chute, Pure Stock `ModuleParachute`:** Every `PRS` part hosts **one** parachute with native KSP safe-speed / shock-temperature gating (`automateSafeDeploy = 0` "When Safe"), native kRPC `0.8.0` `vessel.parts.parachutes` support, and native stock/Trajectories/MechJeb aerodynamics. Zero double-chute combo parts; capsules wanting drogue + main pair one Main with either a stacked `1.25 m` Inline Drogue wafer (`0.16 m`) or `2×` conformal Radial Drogues (`0.08 m` thin).
4. **Complements Restored ReStock Chutes (Zero Bloat):** Uninstalling `RealChute` restores all 5 ReStock stock parachutes (`Mk16`, `Mk16-XL`, `Mk25`, `Mk2-R`, `Mk12-R`) for top-cap nosecones. The **`8`-part `PRS` family** covers every remaining fleet role: inline pass-through docking wafers, ground-guarded runway drag blisters, Duna-capable (`0.005–0.01 atm`) radial drogues/mains, and heavy-lift `Titan 2` S2 booster mains.

---

## 2. Visual Concept Library (Phase 0 — Rev 2 Slim Hardware)

Open in Markdown preview (`Ctrl+Shift+V` in VS Code) to inspect all 4 engineering concept sheets inline.

| # | Sheet | Focus |
|---|---|---|
| 1 | [concept_01_family_lineup.jpg](renders/concept_01_family_lineup.jpg) | Full `8`-Part Ultra-Slim `PRS` Lineup — `3` Inline Wafers (`0.14–0.20 m`) + `5` Flat Conformal Blisters (`0.07–0.14 m`) with Side Silhouettes |
| 2 | [concept_02_hatch_bay_and_led.jpg](renders/concept_02_hatch_bay_and_led.jpg) | Slim Conformal Clamshell Bay (`±105°`), `0.20 m` `PRS-MI12` Wafer Tucked Under `1.25 m` Docking Port (`FreeIva`), & 4-State Micro-Bezel LED |
| 3 | [concept_03_canopies_and_patterns.jpg](renders/concept_03_canopies_and_patterns.jpg) | Three Single-Canopy Geometries (Cruciform / Ribbon / Disk-Gap-Band) + `4` Approved Canopy Patterns + `3` Housing Finishes |
| 4 | [concept_04_fleet_integration.jpg](renders/concept_04_fleet_integration.jpg) | OOPS Fleet Integration with Slim Conformal Hardware (`Helios 2` Rollout · `Athena 3` Splashdown · `Ares 5` Duna Descent) |

![Full 8-Part Ultra-Slim PRS Parachute Family Lineup](renders/concept_01_family_lineup.jpg)

![Slim Conformal Clamshell Bay, Ultra-Slim Inline Wafer Under Docking Port, and 4-State Micro-Bezel Status LED](renders/concept_02_hatch_bay_and_led.jpg)

![Single-Canopy Geometries and B9PartSwitch Custom Canopy Texture Library](renders/concept_03_canopies_and_patterns.jpg)

![OOPS Fleet Integration — Slim Conformal Hardware on Helios 2, Athena 3 and Ares 5](renders/concept_04_fleet_integration.jpg)
*Concept note (`concept_04`): Mission-context art validating the slim `PRS-BG2`/`PRS-MI12`/`PRS-RM1` silhouettes and Cruciform / Apollo Ringsail / Duna Binary canopies (illustrative shorthands: Panel 2 crew hatch drawn open and Panel 3 risers gather on the upper shoulder — production Blender geometry follows `concept_02` with all canopy risers anchored directly inside each pod's recessed bay).*

---

## 3. Verified Stock `ModuleParachute` & `OOPS_Parts.dll` Architecture

All technical behaviors below were verified directly via CIL disassembly of `Assembly-CSharp.dll`, `KRPC.SpaceCenter.dll`, `Deferred.dll`, and `B9PartSwitch.dll`, plus binary `.mu` inspection of all 5 ReStock parachutes.

### 3.1 Runway Drag Chutes (`ModuleOOPSDragParachute : ModuleParachute` Ground-Only Guard)
- **Verified Native `vessel.Landed` Physics:** `ModuleParachute.Deploy()`, `FixedUpdate()`, and `FlightIntegrator.UpdateAerodynamics()` contain **zero** `vessel.Landed` blocks. On touchdown (`60–92 m/s`, `AGL < 50 m`), stock `ModuleParachute` semi-deploys immediately, streams `canopy.forward` (`+Z`) straight aft behind the rolling airframe, applies full aero drag, and `UpdateCut()` auto-cuts cleanly once `speed < autoCutSpeed && vessel.LandedOrSplashed`.
- **Adopted 15-Line Ground-Only Subclass (`PRS-BG1` & `PRS-BG2`):** To guarantee mid-air staging safety in FSW and allow manual pilots to pre-arm drag chutes safely on final approach, `PRS-BG1 'Mistral'` and `PRS-BG2 'Tramontane'` use a lightweight `ModuleOOPSDragParachute : ModuleParachute` inside `OOPS_Parts.dll`:
  ```csharp
  public class ModuleOOPSDragParachute : ModuleParachute
  {
      [KSPField] public bool groundOnly = true;
      protected override bool PassedAdditionalDeploymentChecks()
          => !groundOnly || (vessel != null && vessel.LandedOrSplashed);
  }
  ```
  - **100% kRPC `0.8.0` Native:** Verified in `KRPC.SpaceCenter.dll` IL (`PartModuleList.Contains<ModuleParachute>()` uses `isinst`), so kRPC `vessel.parts.parachutes` discovers and drives `ModuleOOPSDragParachute` identically to stock `ModuleParachute` (`arm()`, `deploy()`, `cut()`, `state`, `safe_state`).
  - **Zero Custom Drag Physics:** Inherits 100% of stock `ModuleParachute` drag cubes, thermal safe-speed checks, inflation curves, and `UpdateCut()`.
- **Fast Rollout Tuning:** `autoCutSpeed = 5.0` (`.cfg`-only), `deployAltitude = 50`, `semiDeploymentSpeed = 1.5`, `deploymentSpeed = 0.6` (`~1.94 s` total inflation on `0.833 s` clips vs stock main's `8.6 s`), `chuteMaxTemp = 800`, `machHeatMultBase = 0.8` (`317 m/s` SL safe speed).

### 3.2 Hinged Hatch Covers & Shallow Recessed Riser Bay (`ModuleOOPSParachuteHousing`)
- **Why Hatch Rotation Belongs in `OOPS_Parts.dll` (Not `semiDeployedAnimation`):** `ModuleParachute` treats `capName` solely as an instant `SetActive(bool)` visibility toggle and never rewinds `Anim` on EVA `Repack()` or replays `Anim` on `CUT` scene reload.
- **Zero-Bug Hierarchy & Slim-Profile Packaging:**
  ```text
  OOPS_PRS_Root               [Animation: ONLY 'semiDeploy' + 'fullyDeploy' canopy bone clips]
  ├── HousingRoot             (target for B9PartSwitch 'housingFinish')
  │   ├── HousingBody         (KSP/Bumped Specular — slim blister/wafer shell + recessed bay pan)
  │   ├── RiserBayInterior    (shallow machined bay pan, forged bridle D-ring & micro-mortar)
  │   ├── PackedCanopyBag     (flat-folded vacuum-packed quilted d-bag)  <-- capName
  │   └── HatchPivot[_L/_R]   (outer-shoulder hinge pin transform, ZERO colliders on hatch leaf)
  │       └── HatchCover[_L/_R]
  ├── StatusLED               (KSP/Emissive/Specular + 64×64 radial _Emissive lens mask — isolated!)
  ├── COLLIDER_Housing        (slim convex collider on base shell only; hatch leaves non-colliding)
  └── CanopyRoot              (rot=(-90°,0,0) so +Z = part +Y, tag='Icon_Hidden') <-- canopyName
      ├── RiserRig            (rot=(+90°,0,0), tag='Icon_Hidden', skinned bones along +Y)
      ├── RiserLines          (SkinnedMeshRenderer, mat slot 0, tag='Icon_Hidden')
      └── CanopyMesh          (SkinnedMeshRenderer, mat slot 0, tag='Icon_Hidden')
  ```
  - **Compact Faceted Mortar Cartridge Bay (`55–95 mm` thin):** Tightly form-fitted stadium mortar dish (`~90%` pack fill) recessed inside the beveled ceramic/titanium shell with a flat-folded vacuum-packed d-bag (`PackedCanopyBag`) sitting snug over a compact machined mortar piston plate and forged titanium bridle shackle; ultra-flush internal-pin twin clamshell doors swing `±105°` clear of flat and curved parent hulls with zero external hinge blisters.
  - **Ultra-Slim Inline Wafer (`0.14–0.20 m` tall) & Honest Single-Side Exit Riser:** `PRS-MI12` (`0.20 m`) and `PRS-DI12` (`0.16 m`) preserve a full `0.66 m` clear central `FreeIva` tunnel (`passThroughNodeA = bottom`, `passThroughNodeB = top`) plus `>= 50 mm` clearance outside SSPXr `dockingPort2`'s recessed `CommonHatch` lip (`R = 0.4114 m`). A compact `~64°` (`±32°`) form-fitted crescent mortar pocket (`~90%` fill) opens via vertical side-hinged twin curved doors (`±105°`, strictly inside `Z in [-0.078, +0.078]`, `22 mm` clear of both `dockingPort2` above and `2.5 m` CM below). Rather than straddling closed wafer walls, the bundled Kevlar riser anchors directly inside the open bay mouth, routes over a rounded stainless-steel exit fairlead lip at the upper bay mouth (`Y = +0.650 m, Z = +0.092 m`), clears `dockingPort2`'s base shoulder (`>= 15 mm`) and top capture ring (`>= 160 mm`), and rises cleanly at a realistic `~5.0°` hang cant.
  - **Lifecycle:** Closed (`0°`) with `PackedCanopyBag` visible in `STOWED`/`ACTIVE` -> stock hides bag and `ModuleOOPSParachuteHousing` swings hatch open (`0° -> 105°` at `420 deg/s`, `~0.25 s`) on `SEMIDEPLOYED` -> holds open on `DEPLOYED`/`CUT` (snapped open on reload) -> stock restores bag and hatch closes (`120 deg/s`) on EVA `Repack` -> includes symmetry-synced VAB/SPH `Preview Hatch` toggle.

### 3.3 Housing Micro-Bezel Status LED Controller (`Deferred`-Native via `part.mpb`)
- **Verified `Part.mpb` Pattern (Zero Highlight Clobber):** Following stock `ModuleColorChanger`, `ModuleOOPSParachuteHousing` writes `_EmissiveColor` (`alpha = 1.0f`) directly into **`part.mpb`** and applies `part.mpb` to `StatusLED` (`KSP/Emissive/Specular` + `64×64` radial `_Emissive` lens mask). Housing and canopy meshes use non-emissive `KSP/Bumped Specular`, so mouseover highlights and `B9PartSwitch` swaps never clobber the LED and emission never leaks.
- **Flush Micro-Bezel Placement:** Recessed `24–38 mm` beveled titanium lens sits flush in the forward aerodynamic nose ramp (radial blisters) or outer collar rim (inline wafers) — adding zero extra profile thickness while staying crisp in external flight camera.
- **Exact State Priority (`LateUpdate` after `ModuleParachute.FixedUpdate`):**

| Priority | Live `ModuleParachute` Condition | LED Color | Linear / HDR RGB (`a = 1.0`) | Operational Meaning |
|---:|---|---|---|---|
| 1 | `HighLogic.LoadedSceneIsEditor` | Dim Glass Standby | `(0.06, 0.08, 0.10)` | Subtle dark lens sheen in VAB/SPH |
| 2 | `deploymentState == DEPLOYED` | **Green** | `(0.08, 1.35, 0.22)` | Canopy fully inflated |
| 3 | `deploymentState == SEMIDEPLOYED` | **Blue** | `(0.08, 0.55, 1.45)` | Reefed / high-altitude drogue stage |
| 4 | `deploymentState == CUT` | **Off** | `(0.00, 0.00, 0.00)` | Cut / spent (awaits EVA repack) |
| 5 | `(STOWED \|\| ACTIVE)` & `atmDensity > 0` & `deploymentSafeState == UNSAFE` *(after `1.2 s` unpack grace)* | **Red** *(2 Hz pulse if `ACTIVE`)* | `(1.45, 0.06, 0.04)` | Unsafe speed/heating; pulsing flags armed-waiting |
| 6 | `deploymentState == ACTIVE` (`SAFE`/`RISKY`/`NONE`) | **Orange** | `(1.40, 0.52, 0.04)` | Armed & waiting for pressure/safe/ground gate |
| 7 | `deploymentState == STOWED` (`SAFE`/`RISKY`/`NONE`) | **Off / Dim** | `(0.00, 0.00, 0.00)` | Dormant on pad / in vacuum |

### 3.4 Isotropic `DRAG_CUBE` Calibration (Fixing Stock's `SetDragVectorRotation` Axis Bug)
- Every `PRS` part ships explicit `SEMIDEPLOYED` and `DEPLOYED` `DRAG_CUBE` entries with equal face products **$A_i \cdot C_{d,i} = K$ ($C_{d,i} \ge 1.0$) across all 6 faces**, ensuring mount-independent subsonic drag area $C_d A_{\text{flight}} = 0.832 \cdot K$ and matching VAB effective diameter $D_{\text{VAB}} = 2\sqrt{1.664 K / \pi}$ on both vertical descents and horizontal runway rollouts.

### 3.5 Procedural Canopy Motion *(APPROVED via Three.js Preview)*
- Operator reviewed and **approved** all three purely visual canopy motion effects prototyped in `mods/OOPS_Parts/parachutes/preview/` (to be ported cleanly into `OOPS_Parts.dll` `ModuleOOPSParachuteHousing` + `OOPSCanopyCollapseGhost` during Phase 3, keeping the Phase 1–3 canopy/riser bone rig compatible with `preview/src/{physics,canopy_rig}.js`):
  1. **Multi-Canopy Ballooning Repulsion + Wind Rustling / Dynamic-Pressure Breathing:** Smooth angular spread pushing neighboring deployed canopies on the same vessel gently apart so clustered radial mains (`Titan 2` `4×`, `Ares 5` `2×`) never interpenetrate, paired with subtle wind rustling and dynamic-pressure breathing during descent.
  2. **Low-Speed Gravity Droop:** Subtle downward sag of trailing drag/main canopies as airspeed decays toward `autoCutSpeed` (`< 15 m/s`).
  3. **Visual Ground-Drape Collapse on Cut (`OOPSCanopyCollapseGhost`):** Brief non-colliding fabric collapse/deflation drape when a parachute cuts on runway rollout or touchdown instead of instant pop-out disappearance.
- **Physics Boundary:** Purely visual bone/transform polish; zero overrides to stock `ModuleParachute` aerodynamic drag, deployment gates, or safe-speed physics.

---

## 4. Custom Canopy Textures & Housing Finishes (`ModuleB9PartSwitch`)

Verified in `B9PartSwitch.dll` IL: `TEXTURE {}` uses `GetComponentsInChildren<Renderer>(includeInactive: true)`, cleanly swapping textures on inactive `SkinnedMeshRenderer` canopies. Both switchers enforce **`affectDragCubes = false`**, and `StatusLED` sits outside both `baseTransform` roots.

### 4.1 Canopy Pattern Switcher (`moduleID = canopyPattern`, `baseTransform = CanopyRoot` — Approved)

| Subtype | VAB Title | Swatch | Visual Character | Best Fit |
|---|---|---|---|---|
| `ReStockOrange` *(default on Main)* | `Classic Orange / White` | `#d95a2b` / `#e6e4df` | Alternating international-orange & warm-white ripstop gores with charcoal apex vent ring | General Kerbin capsules & ReStock fleet matching |
| `ApolloRingsail` | `Apollo Ringsail` | `#c83e28` / `#eceae4` | Warm-white canopy with bold vermilion-orange outer ring & 3 alternating tracking gores | `Athena 3/4` crewed lunar/orbital splashdowns |
| `DunaBinary` | `Duna Binary` | `#c43a24` / `#f0eee9` | Asymmetric red-orange & off-white concentric radial binary rings (Mars 2020 Perseverance homage) | `Ares 3/5`, `Persephone 1` Duna landings |
| `FlightTestChecker` *(default on Drag/Drogue)* | `Hi-Vis Kevlar Checker` | `#e06c1f` / `#282c33` | High-contrast safety-orange, warm-white & woven dark-charcoal Kevlar hazard chevrons/checkers | `Helios 2` runway drag, `Titan 2` booster drogues, flight tests |

### 4.2 Housing Finish Switcher (`moduleID = housingFinish`, `baseTransform = HousingRoot`)

| Subtype | VAB Title | Swatch | Visual Character |
|---|---|---|---|
| `ReStockWhite` *(default)* | `ReStock White` | `#dcdedf` / `#3a4048` | Semi-matte warm off-white ceramic composite (`Smoothness 50–70`) + dark-charcoal pinstripe + role stripe |
| `DarkThermal` | `Dark Thermal` | `#23272e` / `#4b525c` | Matte charcoal ceramic TPS shell (`Smoothness 25–42`) + blackened `Ti-6Al-4V` piano hinges & flanges |
| `BareMetal` | `Bare Machined Metal` | `#b8c2cc` / `#6c7682` | Brushed satin `7075-T6` aluminum housing (`Smoothness 110–140`) + stainless fasteners |

---

## 5. Complete 8-Part `PRS` Family Specification (Revised Ultra-Slim Dimensions)

All parts: `category = Utility`, `VABORGANIZER { organizerSubcategory = parachutes }`, `buoyancyUseCubeNamed = PACKED`, `bodyLiftMultiplier = 0`, `crashTolerance = 12`, `maxTemp = 2500`, `automateSafeDeploy = 0` ("When Safe"), `sound_parachute_open = activate`, `sound_parachute_single = deploy`.

### 5.1 Ultra-Slim Inline Stack Wafers (`3` parts — `attachRules = 1,0,1,1,0`, `ModuleParachute`)

| Part ID | VAB Title | Dia × H (`m`) | Role / Canopy | `FreeIva` | Mass (`t`) | Cost | `clampMinP` / Def `P` (`atm`) | Def Alt (`m`) | Safe SL (`m/s`) (`chuteMaxTemp` / `mhmBase`) | Full `K` (`CdA_flt` `m²`) | Verified Fleet Performance | CTT Tech Node |
|---|---|---|---|:---:|---:|---:|---|---:|---|---|---|--|
| `oops-prs-inline-main-0625` | `PRS-MI06 'Zephyr'` | **`0.625 × 0.14`** | Inline Main · Disk-Gap-Band | — (solid core) | `0.11` | `$480` | `0.01` / `0.04` | `1000` | `264` (`650 K` / `1.0`) | `550` (`458`) | `0.64 t` pod `-> 4.7 m/s`; `1.53 t` `M1 P2` `-> 7.3 m/s` | `survivability` |
| `oops-prs-inline-main-125` | `PRS-MI12 'Alize'` | **`1.25 × 0.20`** | Inline Main · Disk-Gap-Band | **Yes** (`0.66 m` bore) | `0.34` | `$980` | `0.01` / `0.04` | `1000` | `264` (`650 K` / `1.0`) | `2800` (`2330`) | `1×` lands `5.88 t` `Athena 3` at **`6.4 m/s`**; `7.7 t` `Odysseus 1` at `7.3 m/s` | `landing` |
| `oops-prs-inline-drogue-125` | `PRS-DI12 'Chinook'` | **`1.25 × 0.16`** | Inline Drogue · Conical Ribbon | **Yes** (`0.66 m` bore) | `0.16` | `$520` | **`0.005`** / `0.02` | `2500` | **`550`** (`1600 K` / `0.25`) | `140` (`116`) | High-energy `Athena 3/4` & `Odysseus 1` stabilization under docking port | `advLanding` |

### 5.2 Compact Faceted Radial Mortar Cartridges (`5` parts — `attachRules = 0,1,0,0,0`, Ultra-Flush Twin Doors)

| Part ID | VAB Title | Cartridge (`W × L × D m`) | Module / Role / Canopy | Mass (`t`) | Cost | `autoCut` (`m/s`) | `clampMinP` / Def `P` (`atm`) | Def Alt (`m`) | Safe SL (`m/s`) (`chuteMaxTemp` / `mhmBase`) | Full `K` (`CdA_flt` `m²`) | Verified Fleet Performance | CTT Tech Node |
|---|---|---|---:|---:|---:|---:|---|---:|---|---|---|--|
| `oops-prs-radial-drag` | `PRS-BG1 'Mistral'` | **`0.18 × 0.34 × 0.055`** | `ModuleOOPSDragParachute` (`groundOnly=true`) · Compact Drag · Cruciform | `0.08` | `$320` | **`5.0`** | `0.04` / `0.04` | `50` | **`317`** (`800 K` / `0.8`) | `28` (`23.3`) | `1×–2×` brakes `16–30 t` Mk1/Mk2 jets (`0.22–0.45 g` @ `50 m/s`, `~1.9 s` inflate) | `landing` |
| `oops-prs-radial-drag-heavy` | `PRS-BG2 'Tramontane'` | **`0.28 × 0.52 × 0.075`** | `ModuleOOPSDragParachute` (`groundOnly=true`) · Heavy Drag · Cruciform | `0.24` | `$760` | **`5.0`** | `0.04` / `0.04` | `50` | **`317`** (`800 K` / `0.8`) | `95` (`79.0`) | `2×` brakes `Helios 2` (`87–115 t` @ `64–70 m/s` `-> 0.42–0.46 g`; `227 t` @ `92 m/s` `-> 0.36 g`) | `advLanding` |
| `oops-prs-radial-drogue` | `PRS-DR1 'Sirocco'` | **`0.20 × 0.38 × 0.060`** | `ModuleParachute` · Radial Drogue · Conical Ribbon | `0.10` | `$340` | `0.5` | **`0.005`** / `0.02` | `2500` | **`550`** (`1600 K` / `0.25`) | `95` (`79.0`) | `4×` on `Titan 2` S2; `2×` on `Ares 5` / `Persephone 1` Duna (`12+ km` opening) | `survivability` |
| `oops-prs-radial-main` | `PRS-RM1 'Levante'` | **`0.24 × 0.44 × 0.065`** | `ModuleParachute` · Radial Main · Disk-Gap-Band | `0.16` | `$520` | `0.5` | **`0.01`** / `0.04` | `1000` | `264` (`650 K` / `1.0`) | `1400` (`1165`) | `2×` on `5.8 t` `Ares 3` Duna `-> 12.4 m/s` pre-flare; `4×` on `11.5 t` `Persephone 1` `-> 12.4 m/s`; `2×` on `4 t` Kerbin `-> 5.2 m/s` | `survivability` |
| `oops-prs-radial-main-heavy` | `PRS-RM2 'Monsoon'` | **`0.36 × 0.64 × 0.095`** | `ModuleParachute` · Heavy Radial Main · Disk-Gap-Band | `0.42` | `$1,150` | `0.5` | **`0.01`** / `0.04` | `1000` | `264` (`650 K` / `1.0`) | `3340` (`2780`) | `4×` recovers `22.7–27.5 t` `Titan 2` S2 at **`5.7–6.3 m/s`**; `4×` on `20 t` Duna cargo `-> 10.5 m/s` | `heavyLanding` |

*Notes:*
- `SEMIDEPLOYED` cubes scale cleanly at `~15%` of full `K` on Mains and `~30%` on Drogues/Drags for smooth progressive opening loads.
- Drag chutes carry `"drag"` in both `name` and `title` (`fsw/aircraft.py` auto-detection) and `groundOnly = true` in `ModuleOOPSDragParachute` for mid-air safety + pre-arm capability.
- `FreeIva_PRS.cfg` (`:NEEDS[FreeIva]`, colocated in `Parts/parachutes/`) wires `passThroughNodeA = bottom` / `passThroughNodeB = top` on `oops-prs-inline-main-125` and `oops-prs-inline-drogue-125`.

---

## 6. Packaging, Shared Texture Atlases & Phased Roadmap

- **Colocated `GameData/OOPS_Parts/Parts/parachutes/` Layout (`Load(Model)` Rule):** All `8` `.mu` + `.cfg` files share **3 compact texture sets** directly inside `Parts/parachutes/`: `oops_prs_housing_{white,dark,metal}_DIFF.png` + `_NRM.png` (`2048×2048`), `oops_prs_canopy_{orange,apollo,duna,checker}_DIFF.png` + `_NRM.png` (`2048×2048`), and `oops_prs_led_{DIFF,EMISSIVE}.png` (`64×64`).
- **5-Phase Execution Plan:**
  - **Phase 0 (Current Operator Gate — Rev 2):** Approve revised ultra-slim inline wafers (`0.14–0.20 m`) & flat conformal blisters (`0.07–0.14 m`), `ModuleOOPSDragParachute` ground-only guard, Three.js procedural canopy motion verdict, and RealChute retirement plan ([realchute_audit.md](realchute_audit.md)).
  - **Phase 1 — Parametric 3D Blockout & Kinematics:** Pure-Python `kinematics.py` + `test_kinematics.py` (verifying `0` hatch-to-hull collisions across `0°–105°` on thin `70–140 mm` blisters against flat walls and `1.25–5.0 m` cylinders, plus `dockingPort2` Y-bridle clearance on the `0.20 m` `PRS-MI12` wafer) + Blender `4.2.9 LTS` blockouts + animated ping-pong GIFs.
  - **Phase 2 — Cycles PBR Look-Dev & Canopy Shaders:** Refined slim CNC blisters/wafers, flat-folded quilted d-bag, ripstop/Kevlar canopies, all `4` canopy patterns + `3` housing finishes + `4` micro-bezel LED states.
  - **Phase 3 — `OOPS_Parts.dll` (`ModuleOOPSParachuteHousing` + `ModuleOOPSDragParachute`) + Dual Hero `.mu` Prototypes:** Compile plugin, export `PRS-RM1` (or `PRS-BG2`) + `PRS-MI12`, verify via `tools/mu_parser.py` (`0` errors), Craft Studio (`/studio`), and live KSP drop/runway/repack/LED tests.
  - **Phase 4 — Full 8-Part Family Rollout + RealChute Uninstall & Fleet Migration:** Export all 8 parts, execute Section 5 of [realchute_audit.md](realchute_audit.md) (backup -> craft swaps -> vessel terminations -> CKAN uninstall + `rm -rf GameData/RealChute/` -> `Hestia 1` PAW check -> FSW/tools/tests cleanup -> `lint.py` `0/0`).
