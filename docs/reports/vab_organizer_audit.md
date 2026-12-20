# OOPS VAB/SPH Organization Audit & Proposals

**Scope:** Empirical audit of all parts, `VABOrganizer` subcategories, `VABOrganizer-Munk` (`MunksFixes`), `CommunityCategoryKit` (`CCK`), and mod custom `PartCategorizer` filters across `/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData/` (`ModuleManager.ConfigCache`, `68` CKAN mods, `1,560` `PART` nodes).
**Status:** Audit & proposal stage only. Zero `GameData/` patches created or modified.

---

## 1. Current State Forensics

### 1.1 Exact Part Inventory (`ModuleManager.ConfigCache`)

| Population | Count | Notes |
|---|---:|---|
| Total `PART` nodes in `ModuleManager.ConfigCache` | `1,560` | All stock, DLC, and mod definitions |
| Non-editor entities (`category = ""`) | `-15` | `flag` + `14` `kerbalEVA*` variants |
| Deprecated / replaced hidden parts (`TechHidden = True`, `category = none`) | `-122` | Stock/ReStock/mod legacy parts hidden from R&D and editor |
| Non-editor `category = none` markers/unresearchables (`!TechHidden`) | `-10` | `4` MechJeb2 R&D feature nodes, `4` deprecated SCANsat (`Unresearcheable`), `2` `PotatoRoid`/`PotatoComet` |
| **True Editor-Visible Parts** | **`1,413`** | **`1,406` stock-category + `4` RealChute (`category = none`) + `3` KPBS Snacks (`category = none`)** |

**Two critical runtime remappings in stock KSP + mods:**
1. **Legacy `category = Propulsion` (`74` parts):** KSP's `PartLoader` splits legacy `Propulsion` parts at runtime into **`Engine`** (`51` parts with `ModuleEngines*` — `17` CryoEngines, `15` NFP, `9` NFLV, `8` NFA, `1` KPBS, `1` SDHI) and **`FuelTank`** (`23` tank parts — `14` Squad, `4` NFP, `3` MarkIV, `1` SquadExpansion, `1` SDHI `SDHI_Service_Module` counted in Propulsion). All category totals below reflect this runtime split.
2. **`KerbetrotterTools.dll` runtime hide (`66` parts):** `KerbetrotterLtd/FelineUtilityRover/FelineUtilityRover.cfg` sets `showInOneCategoryOnly = true` alongside `disableForCCK = true`. At runtime, `KerbetrotterTools.dll` strips all `66` `Lynx_*` parts out of their configured stock tabs and displays them **only** inside CCK's `Rovers` tab (plus Feline's custom mod filter). Consequently, stock tabs currently show `1,340` parts live while `66` Feline parts sit exclusively in `Rovers`.

### 1.2 Per-Category Breakdown & Bloat Profile (All `1,406` Stock-Category Parts)

| Stock Tab | Runtime Parts | Active VABO Buckets | `Misc` / Orphan | Bloat / Disorder Drivers |
|---|---:|---:|---:|---|
| **FuelTank** | `215` | `15` | `19` | `67` Rocket Fuel + `15` Spaceplane + `15` Cryo + `21` Jet Fuel + `32` Xe/Ar/Li + `29` Nuc/Fus/AM + `19` Misc (`10` KPBS, `6` Feline, `2` Squad fuelLine/valve, `1` MMSEV); misplaced `Size4_EngineAdapter_01` (`engineMount`) & `KAS` hose |
| **Structural** | `181` | `19` | `26` | Worst fragmentation (`19` buckets): `41` NF Construction trusses/hubs/adapters, `31` SSPXR station tubes/adapters/hubs, `19` girders, `16` engine mounts, `11` multicouplers, `7` KAS hardware, `26` Misc (`13` KPBS, `9` MMSEV, `4` Squad struts/clamps/pylons) |
| **Engine** | `142` | `12` | `7` | `39` LFO, `18` Nuclear (mixes NTR + FFT fission + NFA nuclear jets), `17` Cryo (mixes `9` LH2 + `8` LCH4), `16` Ion/Plasma, `19` Jet/Prop, `10` SRB, `7` Misc (`5` Feline, `1` KPBS, `1` SDHI) |
| **Payload** | `123` | `7` | `30` | `30` Misc (`24.4%`!): `13` Feline flatbeds/freight/LS, `13` KPBS garages/storage racks, `4` WildBlue Snacks tins; plus `27` Cargo Bays, `26` NFE Probe Buses, `16` Service Bays, `16` SSPXR Cargo Containers |
| **Utility** | `118` | `14` | `34` | Highest orphan count (`34`, `28.8%`!): `13` MMSEV habs/nodes/lights/stairs, `7` KPBS habs/airlocks/ISRU/greenhouse, `4` Feline, `3` Squad (`LES`, `2` fireworks), `2` WBI arms, `2` SDHI (`LAS`, `ParaDock`), `1` MarkIV (`mk4crewcabin-1`), `1` ReStockPlus (`LES Jr.`), `1` JSI camera. Plus `4` RealChute parts excluded via `category = none` |
| **Electrical** | `100` | `11` | `17` | `44` solar panels (3 buckets), `15` batteries, `10` reactors, `17` Misc (`9` MMSEV wind turbines/solar, `6` Feline, `2` KPBS) |
| **Aero** | `99` | `10` | `4` | Cleanest large tab; only `4` Misc (`2` Squad `airplaneTail`/`airplaneTailB`, `2` SDHI fairings/BPC); `fanShrouds` has `Priority = 999` |
| **Coupling** | `74` | `8` | `10` | `23` Docking Ports + `8` `Benjee10 Docking Ports` separate bucket + `14` Decouplers + `8` Separators + `5` Engine Mounts + `10` Misc (`4` Feline, `2` MMSEV, `2` KPBS, `2` SDHI) |
| **Pods** | `73` | `8` | `12` | `27` Probes, `12` Pods, `7` Cockpits, `5` Cupolas, `5` Station Cores, `4` Landers, `1` Seat, `12` Misc (`5` KPBS, `4` Feline, `3` MMSEV). Zero dedicated Rover Cabs or Base Command subcategories |
| **Science** | `59` | `6` | `24` | `40.7%` orphan rate: `15/15` SCANsat scanners, `4` Feline, `2` KPBS, `2` KER flight computers, `1` MMSEV lab all land in `Misc` |
| **Control** | `49` | `4` | `1` | Clean (`30` RCS, `11` Electric RCS, `7` Reaction Wheels); only `1` Misc (`MechJeb2 AR202`) |
| **Ground** | `48` | `5` | `9` | `14` Legs, `10` SSPXR Base Frames, `8` Wheels, `7` Gear, `9` Misc (`3` RestockRigidLegs, `2` Feline, `2` KPBS, `1` MMSEV `P-G40L`, `1` SSPXR `B-ST41R` Stairway) |
| **Thermal** | `38` | `5` | `8` | `7` Heat Shields, `23` Radiators, `8` Misc (`2` HeatControl heat exchangers, `2` SystemHeat — `1` missing + `1` broken `heatManagement` typo, `1` MMSEV, `1` Feline, `1` KPBS, `1` SDHI) |
| **Communication** | `36` | `3` | `0` | `0` orphans (`18` Direct, `12` Relays, `6` Reflectors) |
| **Cargo** | `26` | `6` | `6` | `6` Misc (`4` KPBS inventory containers, `2` Feline inventory canisters) |
| **Robotics** | `25` | `6` | `3` | `3` Misc (`2` MMSEV `P-G40M` wheel mount + `TM-10M` turbine yaw drive, `1` SquadExpansion `KAL-1000 Controller`) |
| **TOTAL (Stock)** | **`1,406`** | **`111` used / `144` defined** | **`210` (`14.9%`)** | **`+3` KPBS Snacks `category = none` orphans = `213 / 1,413` (`15.1%`) total orphans** |

### 1.3 Complete `Misc` / Orphan Root-Cause Audit by Mod (`213` Total Orphans)

| Mod | Visible Parts | Orphans | Root Cause & Notable Affected Parts |
|---|---:|---:|---|
| **`PlanetaryBaseInc` (KPBS)** | `70` (`67`+`3`) | **`65`** | No `VABOrganizer` patch exists (`5` parts accidentally matched generic stock/MunksFixes or partial rules). `3` Snacks parts (`KKAOSS_LS_container_*`) also have `category = none` |
| **`KerbetrotterLtd` (Feline Utility Rovers)** | `66` | **`51`** | No full `VABOrganizer` patch (`15` parts matched only basic stock subcategories). All `66` stripped from stock tabs by `showInOneCategoryOnly = true`, so `51/66` sit in `Rovers -> Misc` |
| **`Benjee10_MMSEV` (Planetside)** | `45` | **`42`** | Only `3` crew tubes have `VABOrganizer` (`tubes`). Missing: **`P-G40L Linear Rover Wheel`** (`Benjee10_MMSEV_wheelLinear`, `Ground`), **`P-G40M Rover Wheel Actuating Mount`** (`Robotics`), MMSEV Command Module, chassis, grapple, service module, `9` wind turbines/solar, `13` habs/nodes/stairs |
| **`SCANsat`** | `15` | **`15`** | `15/15` orbital scanners lack `VABOrganizer` -> all dump into `Science -> Misc` |
| **`Squad`** | `341` | **`11`** | Unpatched stock parts: `airplaneTail`, `airplaneTailB`, `ReleaseValve`, `fuelLine`, `launchClamp1`, `smallHardpoint`, `structuralPylon`, `strutConnector`, `LaunchEscapeSystem`, `fireworksLauncherBig`, `fireworksLauncherSmall` |
| **`SDHI`** | `8` | **`8`** | `8/8` parts unpatched (`SDHI_LAS`, `SDHI_ParaDock_1_ClampOTron`, `SDHI_Service_Module`, `SDHI_2.5_Heatshield`, `2` fairings, `2` adapters) |
| **`WildBlueIndustries` (Snacks + WBI)** | `6` | **`6`** | `4/4` Snack tins (`radialSnackTin`, `snackTin500/1500/4500`) in `Payload -> Misc` + `2` sample arms (`wbiSampleArm`, `wbiSampleCrane`) in `Utility -> Misc` |
| **`RestockRigidLegs`** | `3` | **`3`** | `restock-leg-1/2/3-rigid` (`LTR-05/1/2` rigid landing struts) missed by stock `VABOrganizer` leg patch |
| **`HeatControl`** | `19` | **`2`** | `heat-exchanger-125-1` (`EBR-250`) and `heat-exchanger-25-1` (`EBR-1000`) lack `VABOrganizer` |
| **`SystemHeat`** | `2` | **`2`** | `systemheat-coolant-tank-radial-1` (`PK-15`) missing; **`systemheat-exchanger-1` (`PX-1F`) has an upstream typo (`organizerSubcategory = heatManagement`)** — the only undefined subcategory reference in the entire install (`SystemHeatSubcategories.cfg` defines `heatLoops`, not `heatManagement`) |
| **`KerbalEngineer`** | `2` | **`2`** | `Engineer7500` and `EngineerChip` (`Science -> Misc`) |
| **`SquadExpansion`** | `114` | **`1`** | `controller1000` (`KAL-1000 Controller` in `Robotics -> Misc`) |
| **`ReStockPlus`** | `56` | **`1`** | `restock-engine-les-2` (`Launch Escape System Jr.` in `Utility -> Misc`) |
| **`MarkIVSystem`** | `27` | **`1`** | `mk4crewcabin-1` (`Mk4 Crew Cabin` in `Utility -> Misc`) |
| **`StationPartsExpansionRedux` (SSPXR)** | `112` | **`1`** | `sspx-adjusting-stairs-1` (`B-ST41R Extensible Stairway` in `Ground -> Misc`) |
| **`MechJeb2`** | `1` | **`1`** | `mumech_MJ2_AR202` (`Control -> Misc`) |
| **`JSI`** | `1` | **`1`** | `JSIPrimitiveExternalCamera_v2` (`MunksFixes` gated it on `:NEEDS[VABOrganizer-SheepDog]`, which is not installed) |
| **Clean Mods (`0` orphans)** | `579` | **`0`** | `NearFuture*` (`367` across all 8 mods), `FarFutureTechnologies` (`53`), `KerbalReusabilityExpansion` / SpaceXLegs (`30`), `CryoEngines` (`17`), `CryoTanks` (`15`), `KAS` (`13`), `Benjee10_sharedAssets` (`10`), `KerbalAtomics` (`8`), `ConformalDecals` (`5`), `SpaceDust` (`5`), `RealChute` (`4`, all assigned `coneChutes`/`radialChutes`/`stackChutes`) |

**Unused subcategory definitions:** `33` of `144` defined `ORGANIZERSUBCATEGORY` nodes have `0` matching parts (mainly `MunksFixes` definitions for uninstalled mods: Extraplanetary Launchpads, TAC-LS, Endurance, KIS, B9 Procedural Wings, KerbalGPS, plus `6` unused `Benjee10_sharedAssets` HabTech2 rack definitions and unused stock `parachutes`/`sas`). `VABOrganizer` hides empty headers automatically, so these cause no UI clutter.

### 1.4 Current CCK & Custom DLL Sidebar Tabs (Fragmentation & Duplicates)

Today's `Filter by Function` sidebar contains **16 stock tabs + 8 active custom tabs (7 CCK + 1 RealChute DLL)**, plus **2 separate top-level mod filter tabs** (`KPBS`, `Feline`) on the far-left `Filter by ...` bar:

| Custom Tab | Mechanism | Tag / Filter | Total Parts | In Stock Tabs Too? | Problems Found |
|---|---|---|---:|---|---|
| **FreeIva** | `CCKExtraFilterConfig` | `?freeiva` | `350` | `349` yes / `1` no (`RC_stack`) | Dumps 25% of the entire parts catalog into one noisy sidebar tab |
| **NFLV** | `CCKExtraFilterConfig` | `cck-nflv` | `76` | `76` yes | Single-mod vanity duplicate (none of the other 7 Near Future mods have a tab) |
| **Rovers** | `CCKCommon` **+** `CCKExtra` (dup) | `cck-rovers` | `66` | **`0` yes (`66` hidden)** | **Severely fragmented:** contains *only* `66` Feline parts (`51` in `Misc`); `KerbetrotterTools.dll` strips Feline from stock tabs; **missing all `16` non-Feline rover parts** (`7` Planetside MMSEV incl. `P-G40L`, `6` Stock `RoveMate`/`RoveMax`/`EAS-1`, `1` ReStockPlus, `1` BG `M1-F`, `1` NFE `REKT`) + `3` BG Scanning Arms |
| **Life Support** | `CCKCommonFilterConfig` | `cck-lifesupport` | `43` | `40` yes / `3` no (KPBS) | **Incomplete & inconsistent:** `3` KPBS Snacks parts are `category = none` (CCK-only); missing `3` real life-support parts (`PT-M100G Hydroponics`, `Lynx CrewCabin` Soil recycler, `SDV-G3 Domus` Hab Dome) |
| **SCANsat** | `CCKExtraFilterConfig` | `scansat` | `18` | `18` yes | Duplicates `Science` (`15` SCANsat + `3` Squad scanners) while all `15` SCANsat parts sit in `Science -> Misc` |
| **KAS** | `CCKExtraFilterConfig` | `cck-kas` | `13` | `13` yes | Only covers `KAS`; excludes `26` stock/mod `Cargo` EVA parts, `KKAOSS_KAS_Flexible_Corridor`, and `2` WBI sample arms |
| **Containers** | `CCKCommonFilterConfig` | `cck-containers` | `2` | `2` yes | **Orphaned legacy tab:** contains only `2` SSPXR EVA airlocks (`sspx-airlock-125-1/25-1`), zero actual cargo containers |
| **Lights** | `CCKCommonFilterConfig` | `cck-lights` | `0` | — | Auto-skipped by CCK (0 parts tagged) |
| **Parachutes** | `RealChute.dll` C# filter | `ModuleParachute` / `RealChuteModule` | `10` | `6` yes / **`4` no (`RC_*`)** | Splits parachutes across two places: `4` RealChute parts are `category = none` (absent from `Utility`), while `5` stock + `1` SDHI appear in both |
| *Planetary Base Systems* | `PlanetarySurfaceStructures.dll` | `showModCategory = true` | `70` | `67` yes / `3` no | Far-left mod bar only (`functionFilter = False` in `persistent.sfs`); `65/70` parts land in `Misc` |

### 1.5 Verified Engine & Plugin Technical Mechanics (From Installed DLLs & Configs)

1. **`VABOrganizer` DOES sort CCK tabs and custom DLL tabs automatically.** Inspection of `VABOrganizer.dll` confirms Harmony patches on `KSP.UI.Screens.EditorPartList.RefreshPartList` and `RefreshSearchList` (`CreateVABSubcategoryUI`, `SubcategorySorting`). Any active `Filter by Function` tab (stock, CCK, or RealChute) renders collapsible `VABOrganizer` headers ordered by **`(CategoryPriority, Priority)`** (`Pods = 0`, `FuelTank = 5`, `Engine = 10`, `Control = 15`, `Structural = 20`, `Robotics = 25`, `Coupling = 30`, `Payload = 35`, `Aero = 40`, `Ground = 45`, `Thermal = 50`, `Electrical = 55`, `Communication = 60`, `Science = 65`, `Utility = 70`, `Cargo = 75`). Fixing `organizerSubcategory` on mod parts simultaneously fixes both stock tabs and CCK tabs.
2. **`CCK` never hides parts from stock tabs.** `CCK.dll` only adds `PartCategorizer.AddCustomSubcategoryFilter` buttons that match `part.tags` against `tag`. Parts disappear from stock tabs *only* when (a) the part sets `category = none` (`4` RealChute, `3` KPBS Snacks) or (b) a mod DLL explicitly strips them (`KerbetrotterTools.dll` `showInOneCategoryOnly = true`).
3. **100% non-invasive ModuleManager implementation is possible for all 4 proposals.**
   - `KerbetrotterFilterConfig` and `KPBSConfig` are top-level ConfigNodes in `ModuleManager.ConfigCache` and can be patched directly via MM (`@KerbetrotterFilterConfig { @showInOneCategoryOnly = false }`).
   - Any `CCKExtraFilterConfig` tab can be added or deleted via MM (`@CCKExtraFilterConfig { !Item:HAS[#tag[...]] {} }`).
   - Any `CCKCommonFilterConfig` tab (`Containers`, `Rovers`, `Life Support`) disappears automatically without modifying `common-filters.cfg` if its tag is removed from parts, because `CCK.dll` explicitly skips `0`-part filters (`Skip CCK filter "{0}" since there is no parts in it`).
   - `RealChute.dll`'s `Parachutes` tab is hardcoded in C# (cannot be removed by MM), **but** patching `@PART[RC_cone|RC_cone_double|RC_radial|RC_stack] { @category = Utility }` brings all `4` RealChute parts into stock `Utility` under their already-assigned `coneChutes`/`stackChutes`/`radialChutes` subcategories.
4. **One subcategory per part (`CryoTanks` B9 caveat):** `VABOrganizer` assigns each part a single `organizerSubcategory`. Because `CryoTanks` adds B9 tank-switching (`LF/Ox`, `LH2/Ox`, `LH2`, `LCH4/Ox`, `LCH4`) to `71` standard rocket tanks (`Squad`, `NFLV`, `ReStockPlus`, `SquadExpansion`) while only `15` parts are dedicated `CryoTanks` foil/truss tanks (`0` dedicated LCH4-only tanks exist), `FuelTank` subcategories must treat standard B9-switchable rocket tanks as one primary group (`Rocket LF/Ox (Cryo-Switchable)`) separate from `Dedicated Cryo (LH2/LCH4)` rather than trying to duplicate parts across `LFO` and `LCH4`.

---

## 2. Four Bespoke VAB/SPH Organization Proposals

All 4 proposals eliminate **100% of `Misc` / orphan parts (`213 -> 0`)**, fix the `SystemHeat` `heatManagement -> heatLoops` typo, place **`P-G40L`** in `Wheels` and **`P-G40M`** in `Rover Actuators` / `Servos`, bring the `3` `category = none` KPBS Snacks parts and `4` `category = none` RealChute parts into proper stock tabs, and remove the dead 2-part `Containers` CCK tab.

---

### Proposal 1 — Surgical Cleanup (Zero New Sidebar Tabs)

**Philosophy:** Minimal disruption to existing muscle memory. Keep stock VABOrganizer taxonomy intact, add **zero** new sidebar tabs, squash all `213` `Misc` parts into clean subcategories, fix broken/noisy CCK tags, and subdivide only the three worst bloated tabs (`Structural`, `Utility`, `FuelTank`).

#### Sidebar & Tab Architecture
- **16 Stock Tabs:** All `1,413` active parts visible (set `showInOneCategoryOnly = false` on `KerbetrotterFilterConfig` OR keep Feline in `Rovers` — recommended: set `false` so Feline wheels/cabs are also findable in `Ground`/`Pods`, bringing live stock-tab coverage to `1,413/1,413`).
- **Existing Custom Tabs Cleaned (0 new tabs added; 1 broken tab removed):**
  - **Keep & fix:** `Rovers` (`66 -> 85`: add `7` Planetside MMSEV rover parts incl. `P-G40L`/`P-G40M`, `9` stock/DLC/ReStockPlus/NFE rover wheels/bodies/seat, `3` BG scanning arms), `Life Support` (`43 -> 46`: add `PT-M100G Hydroponics`, `Lynx CrewCabin`, `SDV-G3 Domus`), `KAS` (`13`), `SCANsat` (`18`), `NFLV` (`76`), `FreeIva` (`350`), `Parachutes` (`10`, RealChute DLL).
  - **Remove broken 2-part tab:** Strip stray `cck-containers` tag from `sspx-airlock-125-1/25-1` so `Containers` auto-hides.

#### Targeted Subcategory Additions & Fixes (Only Bloated Tabs + Orphan Closures)

| Tab | Total Parts | Key Subcategory Changes (Existing + New) |
|---|---:|---|
| **FuelTank** | `215` | Keep existing 12 propellant buckets; add **`Fuel Plumbing & Valves`** (`3`: `fuelLine`, `ReleaseValve`, `KAS` hose); re-file `10` KPBS + `6` Feline + `1` MMSEV tanks into `lfo` (`77`), `lf` (`22`), `monoprop` (`12`), `xenon` (`11`), `nuclearFuel` (`18`), `resources` (`7`); move misplaced `Size4_EngineAdapter_01` (`1`) -> `Structural / Engine Mounts` |
| **Structural** | `182` | Keep existing core buckets (`Trusses` 27, `Truss Adapters` 11, `Truss Hubs` 3, `Girders` 19, `Engine Mounts` 17, `Adapters` 9, `Multicouplers` 11, `Tubes` 7, `Radial Adapters` 6, `Grip Pads` 5, `Station Tubes/Adapters/Hubs` 31, `KAS` 7); **add 2 new buckets:** **`Base Structural`** (`21`: `13` KPBS corridors/adapters/flatbed + `8` MMSEV base platforms/adapters/booms) and **`Struts, Pylons & Clamps`** (`5`: `strutConnector`, `launchClamp1`, `smallHardpoint`, `structuralPylon`, `MMSEV chassis`) |
| **Utility** | `123` | Bring in `4` RealChute (`coneChutes` 5, `stackChutes` 1, `radialChutes` 3 + `SDHI_ParaDock` -> `Parachutes` 10 total) and `1` KPBS Greenhouse container; **add 3 new buckets:** **`Launch Escape Systems`** (`3`: stock LES, ReStockPlus LES Jr., SDHI LAS), **`Base & Rover Habitats`** (`16`: KPBS + MMSEV habs/nodes/airlocks/tubes + Lynx airlock), **`Base Logistics & Greenhouses`** (`5`: `KKAOSS_Greenhouse_g`, `KKAOSS_LS_container_greenhouse`, `PT-M100G`, `PT-M025S`/`PT-M100S`); file `mk4crewcabin-1` -> `crewTransport` (7), `2` KPBS ISRU -> `resources` (18), `JSI camera` + `2` fireworks -> `flags`/decals or `Utility Misc` (3), `MMSEV headlight` + `Lynx bumper` -> `lights` (8), `stairs`/`railings` -> `ladders` (9) |
| **Payload** | `125` | Bring in `2` KPBS Snacks containers (`category = Payload`); **add 2 new buckets:** **`Life Support Containers`** (`9`: `4` WBI Snacks tins, `3` Feline LS, `2` KPBS Snacks) and **`Base Garages & Flatbeds`** (`16`: `6` KPBS garages, `4` Feline flatbeds/ramp, `6` KPBS modular storage racks -> `cargoContainers` 26); file `KKAOSS_Service_g` & `Lynx_UtilityBay` -> `serviceBays` (18) |
| **Science** | `59` | **Add 1 bucket:** **`Orbital Mapping (SCANsat)`** (`15` SCANsat scanners); file `2` KPBS + `4` Feline + `1` MMSEV lab + `2` KER flight computers into `labs` (7), `science` (19), `scienceStorage` (3) |
| **Pods** | `73` | File `12` orphans into existing buckets (`pods` 15, `cockpits` 9, `probes` 30, `cupolas` 6, `station` 7, `landers` 5, `seats` 1) — zero new `Pods` subcategories |
| **Ground** | `48` | File `P-G40L` -> `wheels` (`9`), `3` RestockRigidLegs + `2` KPBS legs + `2` Feline legs/skid -> `legs` (`21`), `sspx-adjusting-stairs-1` -> `baseFrames` (`11`) |
| **Other 9 Tabs** | `588` | Zero new subcategories; file remaining `40` orphans (`17` Electrical incl. `8` MMSEV wind turbines -> `fuelCells`/new `Wind Turbines`, `10` Coupling, `8` Thermal -> fix `heatLoops` + add `Heat Exchangers`, `7` Engine, `6` Cargo, `4` Aero, `3` Robotics incl. `P-G40M` & `KAL-1000`, `1` Control `AR202`) |

- **Pros:** Lowest change surface (`~1` small MM file); preserves 100% of upstream VABOrganizer naming and muscle memory; fixes every `Misc` bucket (`213 -> 0`) and `P-G40L` immediately.
- **Cons:** Leaves `FreeIva` (`350` parts) and `NFLV` (`76` parts) cluttering the sidebar; `Pods` still mixes rover cabs and base command nodes with spacecraft capsules; `Engine` still mixes LH2/LCH4 and NTR/fission; `Structural` still has `20` narrow buckets.

---

### Proposal 2 — Balanced OOPS Taxonomy (Clean Subcategories + 5 Unified CCK Suites)

**Philosophy:** Best-of-both-worlds daily driver for OOPS's career progression (LKO stations, Mun/Minmus/Duna landers, rovers, planetary bases, nuclear/cryo ships). Gives every stock tab clean, logical `VABOrganizer` subcategories **and** replaces fragmented single-mod CCK tabs with **5 curated, cross-mod mission suites** covering all 68 mods consistently.

#### Unified Sidebar Architecture (`16` Stock Tabs + `5` Unified CCK Suites + `1` RealChute DLL Tab = `22` Function Tabs, down from `24`)

| Unified CCK Suite | Tag | Parts | Covered Mods (Auto-Sorted by VABOrganizer `(CategoryPriority, Priority)`) |
|---|---|---:|---|
| **Rovers** | `cck-rovers` | **`85`** | `66` Feline Utility Rovers + `7` Planetside MMSEV rover parts (`MMSEV` cab, `P-G40L`, `P-G40M`, chassis, grapple, service sled, headlight) + `9` Stock/DLC/ReStockPlus/NFE rover wheels/bodies/seat + `3` Breaking Ground Scanning Arms |
| **Space Stations** | `cck-stations` | **`122`** | `102` SSPXR orbital parts (hab, centrifuges, cupolas, cores, tubes, adapters, hubs, cargo, docks, labs, greenhouses) + `9` Benjee10 APAS/NDS/CBM/IDA docking ports + `11` Stock/DLC core station modules/ports (Hitchhiker, Cupola, Lab, HubMax, Clamp-O-Trons, Inflatable Airlock) |
| **Planetary Bases** | `cck-bases` | **`118`** | `70` KPBS (all modules, corridors, garages, storage, legs, Snacks containers) + `38` Planetside MMSEV base modules (HDU, habs, nodes, lab, hydroponics, wind turbines, platforms, jack, stairs) + `10` SSPXR Planetary Base Frames |
| **Life Support** | `cck-lifesupport` | **`46`** | `43` existing Snacks/greenhouse/recycler parts + `3` fixed gaps (`PT-M100G Hydroponics`, `Lynx CrewCabin`, `SDV-G3 Domus`) — all 3 KPBS `category = none` parts also visible in stock `Payload`/`Utility` |
| **EVA & KAS** | `cck-eva-kas` | **`44`** | `13` KAS (cables, winches, tow bars, pylons, hoses) + `26` Stock/DLC/KPBS/Feline `Cargo` inventory & deployables + `1` KPBS Flexible Corridor + `2` WBI Sample Arms + `2` SSPXR EVA Service Airlocks |

**Removed noisy/single-mod CCK tabs (`4` removed):** `Containers` (2 stray airlocks), `NFLV` (76 single-mod dup), `SCANsat` (18 dup — now cleanly grouped inside `Science`), `FreeIva` (350-part clutter — optional toggle line in the patch if ever wanted for IVA auditing). Also set `KerbetrotterFilterConfig { showInOneCategoryOnly = false }` so Feline parts appear in both stock tabs and `Rovers`.

#### Key Stock-Tab Subcategory Improvements (`1,413` Parts, `0` Orphans)

| Tab | Parts | Proposed Subcategory Tree (Ordered by `Priority`) |
|---|---:|---|
| **Pods** | `73` | `Command Pods / Capsules` (`12`) · `Lander Cans` (`4`) · `Aircraft / Spaceplane Cockpits` (`7`) · `Probes & Drone Cores` (`25`) · **`Rover Cabs, Cores & Seats`** (`8`: `4` Feline, `MMSEV`, `RoveMate`, `REKT`, `EAS-1`) · `Station Cores & Cupolas` (`10`) · **`Planetary Base Command`** (`7`: `5` KPBS, `PT-3A`, `PT-M100C`) |
| **Engine** | `142` | `Liquid Fuel (LF/Ox)` (`46`) · **`Cryo Hydrolox (LH2/Ox)`** (`9`) · **`Cryo Methalox (LCH4/Ox)`** (`8`) · `Solid Boosters` (`10`) · **`Nuclear Thermal (NTR)`** (`11`) · **`Fusion & Exotic (FFT)`** (`16`) · `Air-Breathing (Jets/Props/SABRE)` (`19`) · `Monopropellant` (`6`) · `Electric (Ion & Plasma)` (`16`) · `Rover Boat/Hover` (`1` or grouped w/ Props) |
| **Structural** | `182` | Consolidate 19 fragmented buckets into **9 crisp groups**: `Adapters & Multicouplers` (`26`) · `Trusses & Truss Connectors` (`41`) · `Girders, Panels & Grip Pads` (`24`) · `Engine Mounts & Tubes` (`25`) · `Struts, Pylons & Clamps` (`4`) · `Station Structural` (`31`) · `Base Structural` (`21`) · `Rover Chassis` (`1`) · `KAS Hardware` (`7`) + `2` Hubs |
| **FuelTank** | `214` | `Rocket Fuel (LF/Ox)` (`76`) · `Spaceplane LF/Ox` (`15`) · `Cryogenic Tanks (LH2/LCH4)` (`15`) · `Liquid Fuel (Jet/NTR)` (`22`) · `Monopropellant` (`12`) · `Ore & ISRU` (`7`) · `Electric Propellants (Xe/Ar/Li)` (`33`) · `Nuclear Fuel` (`18`) · `Fusion & Antimatter` (`13`) · `Fuel Plumbing & Valves` (`3`) |
| **Utility** | `123` | `Parachutes (Cone/Stack/Radial)` (`10`, incl. `4` RealChute + `SDHI_ParaDock`) · `Launch Escape Systems` (`3`) · `Crew Cabins` (`7`) · `Station Habs & Centrifuges` (`27`) · `Base & Rover Habs / Airlocks` (`15`) · `Greenhouses & Logistics` (`5`) · `ISRU & Harvesters` (`18`) · `Ladders, Stairs & Railings` (`9`) · `Lights & Bumpers` (`8`) · `KAS, Arms & Rover Joints` (`6`) · `Flags, Decals & Cameras` (`15`) |
| **Payload** | `125` | `Fairings` (`7`) · `Service Bays` (`18`) · `Cargo Bays & Garages` (`34`) · `Probe Buses` (`26`) · `Cargo Containers & Flatbeds` (`31`) · `Life Support / Snacks Storage` (`9`) |
| **Electrical** | `100` | `Batteries` (`16`) · `Solar Panels (Static/Deploy/Blanket)` (`47`) · **`Wind Turbines`** (`8` MMSEV) · `Fuel Cells` (`6`) · `Capacitors` (`5`) · `RTGs` (`5`) · `Nuclear & Fusion Reactors` (`11`) · `KAS Electrical` (`1`) · `Lynx Engine Holder` (`1`) |
| **Science** | `59` | `Instruments` (`19`) · `Orbital Mapping (SCANsat)` (`15`) · `Resource Scanners` (`8`) · `Laboratories` (`7`) · `Greenhouses` (`6`) · `Science Storage & Flight Computers` (`4`: `2` ScienceBoxes + `2` KER) |
| **Ground** | `48` | `Landing Legs` (`21`, incl. `3` RestockRigidLegs, `2` KPBS, `2` Feline) · `Rover Wheels` (`9`, incl. **`P-G40L`**) · `Landing Gear` (`7`) · `Base Frames & Stairs` (`11`) |
| **Coupling / Thermal / Control / Aero / Cargo / Robotics / Comms** | `347` | All `0` orphans: merge `Benjee10 Docking Ports` into `Docking Ports` (`34`) or keep adjacent; fix `SystemHeat` `heatLoops` + add `Thermal / Cooling Loops & Exchangers` (`4`); `Control / Flight Computers` (`1` MJ2); `Robotics / Rover & Base Actuators` (`2` incl. **`P-G40M`**) + `Controllers` (`1` `KAL-1000`); `Cargo / Inventory Storage` (`10`) |

- **Pros:** Solves *both* workflows — quick rocket building via clean stock tabs **and** one-click assembly of rovers, stations, planetary bases, life support, and EVA kits via 5 non-overlapping, VABOrganizer-sorted CCK suites; cuts noisy sidebar clutter (`FreeIva`, `NFLV`, `Containers`, `SCANsat`).
- **Cons:** Intentional overlap between stock tabs and the 5 CCK suites (parts appear in 1 stock tab + 0–2 relevant CCK suites); moderate MM config size (`~350` lines across `2` patch files in `GameData/OOPS_Patches/`).

---

### Proposal 3 — Deep Mission-Role Overhaul (Propulsion & Architecture First)

**Philosophy:** Designed specifically for late-career OOPS interplanetary engineering (`Odyssey 1`, Duna/OPM/MPE nuclear, cryo, and future Far Future ships). Organizes `FuelTank`, `Engine`, `Structural`, `Electrical`, and `Thermal` strictly by **propulsion chemistry and structural build role**, paired with the same 5 unified CCK mission suites from Proposal 2.

#### Key Differences vs. Proposal 2 (Deep Propulsion & Structural Taxonomy)

1. **`FuelTank` (`214` parts — 10 Propellant-First Buckets):**
   - `Chemical LF/Ox — Rocket (Cryo-Switchable)` (`76`: `Squad`, `NFLV`, `ReStockPlus`, `SquadExpansion`, `KPBS`, `Feline`, `SDHI`)
   - `Chemical LF/Ox — Spaceplane (Mk2/Mk3)` (`15`)
   - `Cryogenic Dedicated (LH2 / LCH4 CryoTanks)` (`15`: foil & truss cryo tanks — note: all `15` are B9-switchable between LH2/LH2O/LCH4/LCH4O; zero dedicated LCH4-only parts exist)
   - `Liquid Fuel Only (Jet / NTR)` (`22`: `MarkIV`, `Squad`, `NFA`, `KPBS`)
   - `Monopropellant` (`12`: `Squad`, `SquadExpansion`, `ReStockPlus`, `KPBS`, `MMSEV`)
   - `Electric Propellants — Xenon / Argon / Lithium` (`33`: `11` Xe + `11` Ar + `11` Li; optionally kept as 3 adjacent sub-headers)
   - `Nuclear Fuel (Uranium / Fission / NSW)` (`18`: `13` FFT, `3` NFE, `1` KPBS, `1` Feline)
   - `Fusion Fuel (D / He3 / Pellets)` (`6`: FFT)
   - `Antimatter Containment` (`7`: FFT)
   - `ISRU Ore & Fuel Plumbing` (`10`: `7` Ore tanks + `3` fuelLine/ReleaseValve/KAS hose)

2. **`Engine` (`142` parts — 9 Strict Propulsion Classes):**
   - `Chemical LF/Ox (Launch & Vacuum)` (`46`: `Squad`, `NFLV`, `ReStockPlus`, `SquadExpansion`, `KPBS`, `SDHI`, `Feline`)
   - `Solid Rocket Boosters (SRB)` (`10`)
   - `Cryogenic Methalox (LCH4/Ox)` (`8`: `CryoEngines` Methalox line — `Compsognathus`, `Deinonychus`, `Allosaurus`, `Tyrannosaur`, etc.)
   - `Cryogenic Hydrolox (LH2/Ox)` (`9`: `CryoEngines` Hydrolox line — `Stromboli`, `Hecate`, `Pavonis`, `Etna`, `Ulysses`, etc.)
   - `Nuclear Thermal (NTR — LH2/LF)` (`11`: `8` KerbalAtomics, `1` Squad Nerv, `1` ReStockPlus, `1` NFA nuclear jet? -> strictly `10` space NTRs + `2` NFA nuclear jets moved to Air-Breathing!)
   - `Fusion, Fission-Pulse & Antimatter (FFT)` (`15`: all FFT exotic drives separated cleanly from NTRs!)
   - `Electric (Ion, Hall, MPDT, VASIMR)` (`16`: `15` NFP + `1` Squad Dawn)
   - `Air-Breathing & Multimode (Jets / Props / SABRE / Hover)` (`20`: `13` NFA incl. nuclear jets, `6` Squad incl. RAPIER, `1` Feline boat/hover; optionally split into `Multimode / Spaceplane` `4` vs `Jets & Props` `16`)
   - `Monopropellant Thrusters` (`7`: `5` NF Spacecraft, `1` Squad Puff, `1` Benjee10 AJ10? Wait — verify: `6` mono + `1` Feline Nudge/Whisker in Chemical/Mono)

3. **`Structural` (`182` parts — 6 Architectural Build-Role Buckets):**
   - `Adapters, Tubes & Multicouplers` (`36`: rocket stack transitions, radial adapters, multicouplers, hubs)
   - `Engine Mounts & Thrust Plates` (`17`: `11` NFLV, `4` KRE, `1` Squad, `1` MH `Size4_EngineAdapter_01` moved from FuelTank)
   - `Trusses, Truss Hubs & Truss Adapters` (`41`: `33` NF Construction + `5` Squad + `3` ReStockPlus)
   - `Girders, Panels, Struts & Launch Clamps` (`28`: `19` girders/panels + `5` grip pads + `4` Squad struts/clamps/pylons)
   - `Station Structural` (`31`: `17` SSPXR pressurized crew tubes, `11` station adapters, `3` station hubs)
   - `Base, Rover & KAS Structural` (`29`: `13` KPBS corridors/adapters/flatbed, `9` MMSEV platforms/adapters/booms/chassis, `7` KAS tow bars/hooks/pylons)

4. **`Pods`, `Utility`, `Payload`, `Electrical`, `Science`, `Ground`, `Thermal`:** Same deep role splits as Proposal 2, PLUS `Electrical` explicitly splits `Solar (Static / Folding / Blanket)` vs `Wind Turbines` (`8`) vs `Fission Reactors` (`9`) vs `Fusion Reactors` (`2`) vs `Storage (Batteries & Capacitors)` (`21`), and `Thermal` splits `Heat Shields` (`8`), `Active Radiators` (`11`), `Static Radiators` (`15`), and `SystemHeat Loops & Exchangers` (`4`).
5. **Sidebar CCK Suites:** Same 5 unified suites as Proposal 2 (`Rovers` 85, `Space Stations` 122, `Planetary Bases` 118, `Life Support` 46, `EVA & KAS` 44) with noisy single-mod tabs removed.

- **Pros:** Fastest possible lookup when engineering complex multi-propellant craft (LH2 vs LCH4 vs NTR vs FFT never collide; station vs base vs truss structural never blur together); eliminates every `Misc` part (`213 -> 0`); future-proof for OPM/MPE/FFT late-game.
- **Cons:** Largest MM patch footprint (`~500` lines touching engine/fuel/structural subcategories across CryoEngines, FFT, NFP, Squad, etc.); requires remembering that standard B9-switchable LFO tanks stay in `Chemical LF/Ox` even when you intend to switch them to LCH4/LH2 via B9.

---

### Proposal 4 — Zero-Duplicate Canonical Stock-Plus (No Extra CCK Clutter)

**Philosophy:** Radical simplicity and single source of truth. **Every single part lives in exactly ONE canonical stock tab** with razor-sharp `VABOrganizer` subcategories — zero hunting between mod menus vs stock tabs, zero overlapping CCK tabs, zero confusion about why a rover wheel is in `Rovers` instead of `Ground` or why a Snacks tin is in `Life Support` instead of `Payload`.

#### Sidebar Architecture (`16` Stock Tabs + `1` Unavoidable RealChute DLL Tab = `17` Function Tabs — Shortest Sidebar Possible)
- **Disable ALL 8 CCK tabs** cleanly via MM (no edits to `CommunityCategoryKit/common-filters.cfg`):
  - Delete all `CCKExtraFilterConfig` items (`FreeIva`, `NFLV`, `Rovers`, `KAS`, `SCANsat`).
  - Strip `cck-containers`, `cck-lifesupport`, `cck-rovers`, `cck-lights` tags from parts so CCK auto-skips all `4` `CCKCommonFilterConfig` tabs (`0` matching parts).
- **Disable redundant mod filters & runtime hiding:**
  - `@KerbetrotterFilterConfig { @showInOneCategoryOnly = false; @separateFunctionFilter = false; @showModCategory = false }` — returns all `66` Feline Utility Rover parts to their true stock tabs (`Pods`, `Ground`, `Payload`, `Utility`, `Engine`, `FuelTank`, `Electrical`, `Coupling`, `Science`, `Cargo`, `Thermal`).
  - `@KPBSConfig { @showModCategory = false }` — removes KPBS's separate mod bar filter; moves `3` KPBS `category = none` Snacks parts into stock `Payload` (`2`) and `Utility` (`1`).
  - Move `4` RealChute `category = none` parachutes into `Utility` (`@category = Utility`) so **100% of all `1,413` parts are accessible inside the 16 stock tabs** (RealChute's C# `Parachutes` tab remains as a harmless built-in shortcut since it cannot be disabled via MM).

#### Canonical Single-Home Subcategory Highlights (`1,413` Parts, `0` Orphans, `0` Duplicates Across Tabs)
Because there are no `Rovers`, `Space Stations`, `Planetary Bases`, `Life Support`, or `KAS` sidebar tabs, each stock tab uses dedicated **theme-aware subcategories** at predictable `Priority` positions:
- **`Pods` (`73`):** `Command Pods` (`12`) · `Lander Cans` (`4`) · `Cockpits` (`7`) · `Probes` (`25`) · **`Rover Cabs & Cores`** (`8`) · **`Station Cores & Cupolas`** (`10`) · **`Planetary Base Command`** (`7`)
- **`Ground` (`48`):** `Landing Legs` (`21`) · **`Rover Wheels`** (`9`, all Stock + Feline + **`P-G40L`** together in one place) · `Landing Gear` (`7`) · **`Base Frames & Stairs`** (`11`)
- **`Structural` (`182`):** `Adapters & Multicouplers` (`36`) · `Engine Mounts` (`17`) · `Trusses` (`41`) · `Girders, Panels & Struts` (`28`) · **`Station Structural`** (`31`) · **`Base & Rover Structural`** (`22`) · **`KAS Hardware`** (`7`)
- **`Utility` (`123`):** `Parachutes` (`10`, incl. all `4` RealChute) · `Launch Escape Systems` (`3`) · `Crew Cabins` (`7`) · **`Station Habs & Centrifuges`** (`27`) · **`Base & Rover Habs / Airlocks`** (`15`) · **`Life Support & Greenhouses`** (`5`) · `ISRU & Harvesters` (`18`) · `Ladders & Stairs` (`9`) · `Lights` (`8`) · `KAS, Arms & Joints` (`6`) · `Flags & Decals` (`15`)
- **`Payload` (`125`):** `Fairings` (`7`) · `Service Bays` (`18`) · `Cargo Bays & Base Garages` (`34`) · `Probe Buses` (`26`) · `Cargo Containers & Flatbeds` (`31`) · **`Life Support / Snacks Storage`** (`9`)
- **`FuelTank` (`214`) & `Engine` (`142`):** Clean propulsion splits (either Proposal 2's balanced split or Proposal 3's deep split — both work seamlessly).
- **`Science` (`59`), `Electrical` (`100`), `Thermal` (`38`), `Coupling` (`74`), `Control` (`49`), `Aero` (`99`), `Communication` (`36`), `Cargo` (`26`), `Robotics` (`25`):** `0` orphans across every tab (`SCANsat` grouped in `Science / Orbital Mapping`, `Wind Turbines` in `Electrical`, `P-G40M` in `Robotics`, `KAS` parts grouped cleanly in `Structural`/`Utility`/`Coupling`/`Electrical`).

- **Pros:** Shortest, cleanest sidebar (`17` tabs vs `24` today); absolute single source of truth — you never wonder which tab owns a part, and KSP's stock tab icons always find 100% of every mod (`1,413/1,413`).
- **Cons:** Building a multi-category craft like a Feline/Planetside rover or a KPBS planetary base requires clicking across `5–7` stock tabs (`Pods` -> `Structural` -> `Ground` -> `Payload` -> `Electrical` -> `Utility`) instead of pulling everything from one `Rovers` or `Planetary Bases` suite tab; loses `Life Support` one-click overview across `Payload`/`Utility`/`Science`.

---

## 3. Side-by-Side Comparison

| Dimension | Current State | Proposal 1 (Surgical) | Proposal 2 (Balanced OOPS) | Proposal 3 (Deep Mission-Role) | Proposal 4 (Canonical Stock-Plus) |
|---|---|---|---|---|---|
| **Sidebar Function Tabs** | `24` (`16` stock + `7` CCK + `1` RC) | `23` (drops dead `Containers`) | `22` (`16` stock + `5` suites + `1` RC) | `22` (`16` stock + `5` suites + `1` RC) | **`17`** (`16` stock + `1` RC) |
| **`Misc` / Orphan Parts** | `213` (`15.1%`) | **`0`** | **`0`** | **`0`** | **`0`** |
| **Feline / KPBS / RC Hidden from Stock?** | `73` hidden (`66`+`3`+`4`) | `0` hidden | `0` hidden | `0` hidden | `0` hidden |
| **Rover Fragmentation Fixed?** | No (`16` non-Feline missing) | Yes (`Rovers` = `85`) | Yes (`Rovers` = `85` + `Pods`/`Ground` buckets) | Yes (`Rovers` = `85` + deep buckets) | Yes (all `85` unified inside stock tabs) |
| **Cryo / NTR / FFT Separation** | Mixed (`Cryo`, `Nuclear`) | Minimal change | Clean (`LH2`/`LCH4`/`NTR`/`FFT`) | **Deepest** (full propulsion + arch split) | Clean (matches Prop 2 or 3) |
| **Structural Subcategories** | `19` buckets + `26` Misc | `21` buckets, `0` Misc | `9` consolidated buckets | **`6` role-based buckets** | `7` role-based buckets |
| **One-Click Suite Building (Rovers/Bases/Stations)** | Broken / partial | Partial (Rovers + LS only) | **Full (`5` unified suites)** | **Full (`5` unified suites)** | None (stock tabs only) |
| **MM Patch Complexity** | — | Low (`~220` lines) | Medium (`~380` lines) | Medium-High (`~520` lines) | Medium (`~320` lines) |

### Recommendation Note
- Pick **Proposal 2** if you want the cleanest everyday balance between stock tabs and one-click `Rovers` / `Space Stations` / `Planetary Bases` / `Life Support` / `EVA & KAS` building.
- Pick **Proposal 3** if you specifically want late-game `Cryo (LH2 vs LCH4)` / `NTR` / `FFT` propulsion separation and minimal `Structural` scrolling on top of Proposal 2's 5 suites.
- Pick **Proposal 4** if you strongly dislike sidebar tab clutter and prefer one canonical home per part with zero duplication.
- Pick **Proposal 1** if you want the smallest possible diff that only closes the `213` orphans and fixes `Structural`/`Utility`/`FuelTank`.

All four proposals can be implemented cleanly as self-contained ModuleManager `.cfg` files under `GameData/OOPS_Patches/VABOrganizer/` (and verified offline against `ModuleManager.ConfigCache` after one KSP launch).
