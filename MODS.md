# OOPS Mod Inventory & Local Fixes

Single source of truth for custom ModuleManager patches, manually installed mods, and CKAN-managed mods in the OOPS career install. Run `.venv/bin/python tools/export_mods.py` after adding or removing CKAN mods to refresh Section 3 automatically without touching Sections 1–2.

## 1. Custom Patches & Local Fixes
All local fixes live in `GameData/OOPS_Patches/` so original mod files remain untouched and CKAN updates stay clean.

| Date | Mod & Symptom | Patch / Location | Change Applied | How to Revert |
|---|---|---|---|---|
| 2026-12-13 | **Minor Planets Expansion (`MPE`)** — Kopernicus startup popup (`Could not find built-in texture MinmusSnowBoulder / MinmusIceBoulder / MinmusBoulder` on `Flake`, `Havous`, `Kal`) | [MPE_MinmusBoulderFix.cfg](file:///mnt/c/Program%20Files%20%28x86%29/Steam/steamapps/common/Kerbal%20Space%20Program/GameData/OOPS_Patches/MPE_MinmusBoulderFix.cfg) | `@Kopernicus:NEEDS[MPE]:AFTER[MPE]` appends the missing ` [Diffuse]` suffix to `IceBoulder` and `SnowBoulder` `mainTex` / `bumpMap` on `Flake`, `Havous`, and `Kal`. | Delete `GameData/OOPS_Patches/MPE_MinmusBoulderFix.cfg` and restart KSP (ModuleManager auto-rebuilds its cache). |
| 2026-12-13 | **RealChute (`RealChute`)** — Default patches hide all 5 stock/ReStock chutes (`category = none`) and swap `ModuleParachute` -> `RealChuteModule`, risking active craft (`Hestia 1` `Mk1-3` lifeboat) | `GameData/RealChute/Patches/RC_ReStockPatches.cfg.disabled` & `RC_StockPatches.cfg.disabled` | Renamed both stock-replacement patches to `.cfg.disabled` so all 5 stock/ReStock chutes stay untouched `ModuleParachute` while all new `RealChute` + `SDHI ParaDock` parts work normally. | Rename `.cfg.disabled` back to `.cfg` and restart KSP. |
| 2026-12-13 | **SDHI Service Module System (`SDHI-ServiceModuleSystem`)** — Sets `RestockIgnore = True` on `mk1-3pod`, reverting `Mk1-3` from ReStock back to Squad's stock model | `GameData/SDHI/Service Module System/MM_configs/SDHI_SMS_MMPatch_Mk1-3_Pod_Umbilical_Interface.cfg.disabled` | Renamed patch to `.cfg.disabled` to preserve ReStock's `Mk1-3` pod model (`SDHI ParaDock` and all other SDHI parts remain active). | Rename `.cfg.disabled` back to `.cfg` and restart KSP. |
| 2026-12-13 | **Performance Tuning (KSP + Scatterer + Volumetric Clouds + Parallax)** — Redundant 8x MSAA under `Deferred`, 8K Scatterer shadows, heavy overcast cloud godrays/light volume, Parallax scatter rebuild & small/med rock collisions | `settings.cfg`, `GameData/Scatterer/config/config.cfg`, `GameData/StockVolumetricClouds/raymarchedClouds.cfg`, `GameData/ParallaxContinued/Config/ParallaxGlobalSettings.cfg` | `ANTI_ALIASING: 8 -> 0` (kept `REFLECTION_PROBE_REFRESH_MODE = 1` per Deferred requirement); `unifiedCamShadowResolutionOverride: 8192 -> 4096`, `raymarchedGodraysStepCount: 50 -> 24`; `horizontalResolution: 224 -> 160`; Parallax `densityMultiplier: 1 -> 0.75`, `rangeMultiplier: 1 -> 0.75`, `collisionLevel: 2 -> 3`, `colliderLookaheadTime: 10 -> 2`. | Restore the original numeric values in each file (or via KSP Settings / Scatterer / Parallax in-game menus). |
| 2026-12-15 | **Cubic-Family Struts (`NearFutureConstruction` + `ReStock`)** — Add white thermal-blanket (`Insulated`) B9PartSwitch variant matching ReStock `Modular Girder Segment` | [CubicStrut_Insulated.cfg](file:///mnt/c/Program%20Files%20%28x86%29/Steam/steamapps/common/Kerbal%20Space%20Program/GameData/OOPS_Patches/CubicStrut_Insulated.cfg) | Appends scaled `ReStock/Assets/Structural/restock-truss-1` (`strutCube`, `truss-micro-02`) and `restock-truss-2` (`truss-micro-01`) models with `ModuleB9DisableTransform` hiding bare girders and adds an `Insulated` subtype (`GirderBlankets`/`GirderXLBlankets` + `COLLIDER`) inside `meshSwitch`. | Delete `GameData/OOPS_Patches/CubicStrut_Insulated.cfg` and restart KSP (ModuleManager auto-rebuilds its cache). |
| 2026-12-16 | **KSP Retooled (`1.13.0.11134`, Unity 6.7) + DX12 / FSR 4.1.2 + Scatterer AA Fix** — Engine modernization (`111.8 s -> 49.6 s` boot, `Hestia 1` `20–30 -> 40–50 FPS`, mipmap streaming) & elimination of camera zoom/pan blur | Steam Launch Options (`-popupwindow -force-d3d12`), `settings.cfg`, `GameData/Scatterer/config/config.cfg` | Patched Steam KSP 1.12.5 via KSP Retooled Launcher (auto-skips `KSPCommunityFixes.dll`, loads `KSPBurst.zRetooled`); enabled DX12 + **FSR 4.1.2 Balanced** (`2560×1440`) on RX 9070 XT; set Scatterer `useTemporalAntiAliasing = False` and `useSubpixelMorphologicalAntialiasing = False` so FSR handles AA with native motion vectors. Pre-migration backup (`saves/`, `Ships/`, `settings.cfg`, `CKAN/`): `/home/schau/ksp_backups/oops_pre_retooled_2026-12-16.tar.gz` (`290 MB`). | Run **Uninstall** in KSP Retooled Launcher (restores `.retooled/` backup), remove `-force-d3d12` from Steam Launch Options, and restore `useSubpixelMorphologicalAntialiasing = True` / `useTemporalAntiAliasing = True` in `Scatterer/config/config.cfg` (or restore from the `tar.gz` backup). |
| 2026-12-18 | **SC-9001 Science Jr. (`ReStock`)** — Add Dark `ModulePartVariants` theme matching `FL-T200 Dark` | [ScienceJr_Dark.cfg](file:///mnt/c/Program%20Files%20%28x86%29/Steam/steamapps/common/Kerbal%20Space%20Program/GameData/OOPS_Patches/ScienceJr_Dark.cfg) + `Textures/restock-materialbay-125-dark.png` | `@PART[science_module]:HAS[~RestockIgnore[*]]:NEEDS[ReStock]:AFTER[000_ReStock]` adds `White` (default) and `Dark` (`#4c4f47` exterior matching `FL-T200 Dark`) variants on `restock-science-1` while leaving the ReStock interior bay (`Mat[1..5]` on `restock-science-2`) and blue caution stripes untouched. | Delete `GameData/OOPS_Patches/ScienceJr_Dark.cfg` and `GameData/OOPS_Patches/Textures/restock-materialbay-125-dark.png`, then restart KSP. |
| 2026-12-19 | **Snacks Containers (`Snacks` + `ReStock`)** — Replace glossy (`Alpha = 255`) 2012/2013 stock textures with matte ReStock-grade `ISS Logistics` & `HTV Cargo` `ModulePartVariants`, and upgrade `radialSnackTin` to ReStock's 1:1 `restock-fueltank-rcs-radial-2.mu` | [Snacks_ReStock.cfg](file:///mnt/c/Program%20Files%20%28x86%29/Steam/steamapps/common/Kerbal%20Space%20Program/GameData/OOPS_Patches/Snacks_ReStock.cfg) + `Textures/snacks-{inline,radial}-{logistics,cargo}{,_NRM}.png` | `:NEEDS[SnacksUtils,ReStock]:AFTER[000_ReStock]` keeps `FL-T100_A/200_A/400_A.mu` nodes/colliders untouched on `snackTin500/1500/4500` (100% active-vessel safe for `Hestia 1` & LKO Depot), swaps `radialSnackTin` onto `restock-fueltank-rcs-radial-2.mu` (`1,684` tris, identical `node_attach`), and adds matte-alpha (`median 40`) `ISS Logistics` (default) and `HTV Cargo` themes with matched `*_NRM.png` normal maps. | Delete `GameData/OOPS_Patches/Snacks_ReStock.cfg` and `GameData/OOPS_Patches/Textures/snacks-*.png`, then restart KSP. |
| 2026-12-20 | **OOPS VAB/SPH Taxonomy (`VABOrganizer` + `CCK` + `RealChute`)** — Eliminate `Misc` orphans, remove cluttered/duplicate mod tabs (`FreeIva`, `NFLV`, `SCANsat`, `Containers`), merge `Spaceplane Fuel` into `Jet & Spaceplane Fuel`, and enforce `0%` duplication across `20` Function tabs (`16` stock incl. populated `Cargo` + `4` exclusive CCK suites) | [OOPS_VABOrganizer.cfg](file:///mnt/c/Program%20Files%20%28x86%29/Steam/steamapps/common/Kerbal%20Space%20Program/GameData/OOPS_Patches/OOPS_VABOrganizer.cfg) | `:FINAL` MM patch assigns all active editor parts (`0` `Misc`), merges `MunksFixes` `lfoSpaceplane` (`15` Mk2/Mk3 LFO fuselages/adapters) into `lf` (`Jet & Spaceplane Fuel`), adds `Science -> SCANsat Scanners` (`15`), collapses `Structural` cleanly via explicit `@PART` rules (`Grip Pads` -> `girders`), moves `13` engine mounts to `FuelTank`, populates stock `Cargo` with all `EVA & KAS` parts (`0` empty tabs), unifies `10` chutes into `Utility -> Parachutes`, and partitions specialty parts strictly 1-to-1 into `4` exclusive CCK suites (`Rovers`, `Space Stations`, `Planetary Bases`, `Life Support`) using stock `Squad/PartList/SimpleIcons/*`. | Delete `GameData/OOPS_Patches/OOPS_VABOrganizer.cfg` and restart KSP. |
| 2026-12-20 | **OOPS Mod RMB Footers & RealChute Dedupe (`VABOrganizer` + `RealChute`)** — Append RichText `[Mod: ...]` RMB tooltip footers (`QuickSearch`-compatible, zero thumbnail clutter) and cleanly remove `RealChute`'s runtime duplicate `Parachutes` sidebar tab | [OOPS_PartBadges.dll](file:///mnt/c/Program%20Files%20%28x86%29/Steam/steamapps/common/Kerbal%20Space%20Program/GameData/OOPS_Patches/Plugins/OOPS_PartBadges.dll) (source: [mods/OOPS_Patches/part_badges/](file:///home/schau/code/ksp/mods/OOPS_Patches/part_badges/)) | `net472` KSP plugin auto-detects modded `GameData/` folders from `partUrl` (leaving stock `Squad`/`SquadExpansion` untouched), appends `<color=#8ecae6><b>[Mod: ...]</b></color>` to `description` without altering `manufacturer`, and restores `RealChute` parts to `Utility` after `RCToolbarManager.Awake()` when `OOPS_VABOrganizer.cfg` is present. | Delete `GameData/OOPS_Patches/Plugins/OOPS_PartBadges.dll` and restart KSP. |
| 2026-12-20 | **OOPS Aerospace Custom Parts (`ALR` 5-Size Family)** — Native Blender `4.2.9 LTS` + `io_object_mu` articulated rigid landing leg rings (`ALR-06 'Surveyor'`, `ALR-12 'Viking'`, `ALR-18 'Phoenix'`, `ALR-25 'Insight'`, `ALR-37 'Intrepid'`, `0.625 m`–`3.75 m`) | [OOPS_Parts/](file:///mnt/c/Program%20Files%20%28x86%29/Steam/steamapps/common/Kerbal%20Space%20Program/GameData/OOPS_Parts/) (source: [mods/OOPS_Parts/blender/](file:///home/schau/code/ksp/mods/OOPS_Parts/blender/), [mods/OOPS_Parts/plugin/](file:///home/schau/code/ksp/mods/OOPS_Parts/plugin/)) | 5 distinct structural tiers with procedural `.mu` (`2048×2048` Cycles PBR -> Deferred `_DIFF`+Alpha / `_NRM` colocated in `Parts/ALR/`), `B9PartSwitch` (`3/4/6`-Leg, `Slim Flange`/`Compact Rimless`, `#1/#3/#4/#6` footpads, `Flight Metal`/`Dark Thermal` DLC black-chrome), and `OOPS_Parts.dll` (`ModuleOOPSArticulatedLeg`: live VAB/Flight/kRPC `Target Splay 30–60°` + independent `Leg Length 0.70–1.35x` on zero-bounce rigid colliders). | Delete `GameData/OOPS_Parts/` and restart KSP. |
| 2026-12-21 | **OOPS Aerospace Custom Parts (`Big-S Wing Connectors` 4-Part Family)** — Native Blender `4.2.9 LTS` + `io_object_mu` wet Big-S structural wing connectors (`oopsBigSWingSquare` Type A 6m, `oopsBigSWingRect` Type B 3x6m, `oopsBigSWingSquare375` Type C 3.75m, `oopsBigSWingRect188` Type D 1.88x3.75m) | [bigs_wings/](file:///mnt/c/Program%20Files%20%28x86%29/Steam/steamapps/common/Kerbal%20Space%20Program/GameData/OOPS_Parts/Parts/bigs_wings/) (source: [mods/OOPS_Parts/wings/](file:///home/schau/code/ksp/mods/OOPS_Parts/wings/)) | Exact `0.648 m` stock `ShuttleDeltaWing.mu` root airfoil profile (`5.95 m` pair mates flush with stock `Big-S Delta Wing`; `3.75 m` pair centered on `1.875 m` grid), `2400 K` thermal rating, stock Big-S scaling (`0.10 t/lift`, `60 LF/lift`, `600 funds/lift`), stock-calibrated `_SpecColor=0.50` / `_Shininess=0.40` & matte white (`169/169/169 A=3`) / Dark Thermal (`46/47/49 A=68`) `2048×2048` `_DIFF`+Alpha / `_NRM`, orthogonal `B9PartSwitch` (`edgeSwitch`: `Curved LE` / `Flat LE` / `Flat Slab (LE & TE)` with per-variant convex `MeshCollider`, `finishSwitch`: `Shuttle White` / `Dark Thermal`), and `VABORGANIZER { organizerSubcategory = wings }`. | Delete `GameData/OOPS_Parts/Parts/bigs_wings/` and restart KSP. |
| 2026-12-21 | **OOPS Aerospace Custom Parts (`Big-S Straight Elevons` 2-Part Family)** — Native Blender `4.2.9 LTS` + `io_object_mu` non-tapered Big-S control surfaces (`oopsBigSElevonLarge` Big-S Straight Elevon 2, `oopsBigSElevonSmall` Big-S Straight Elevon 1) | [bigs_elevons/](file:///mnt/c/Program%20Files%20%28x86%29/Steam/steamapps/common/Kerbal%20Space%20Program/GameData/OOPS_Parts/Parts/bigs_elevons/) (source: [mods/OOPS_Parts/elevons/](file:///home/schau/code/ksp/mods/OOPS_Parts/elevons/)) | Constant-chord (`2.138 m × 2.925 m` Large / `1.425 m × 1.950 m` Small) straight profiles extracted directly from stock `ShuttleElevonB/A.mu` (`KSP/Specular` `0.50/0.40`, matching `Elevon` hinge polarity `±25°`, `2400 K`, proportional area-scaled lift/mass/cost), colocated `1024×1024` textures rectified straight from `ShuttleWings.dds` / `ShuttleWings_Dark.png`, `B9PartSwitch` `finishSwitch` (`Shuttle White` / `Dark Thermal`), and `VABORGANIZER { organizerSubcategory = controlSurfaces }`. | Delete `GameData/OOPS_Parts/Parts/bigs_elevons/` and restart KSP. |
| 2026-12-22 | **OOPS Aerospace Custom Parts (`RHF` 4-Size Reusable Hinged Fairing Family)** — Native Blender `4.2.9 LTS` + `io_object_mu` `2/2/3/4`-jaw reusable clamshell/lotus/quad fairings (`oops-rhf-250` `RHF-25 'Hippo'` `2.5 m`, `oops-rhf-375` `RHF-37 'Saltie'` `3.75 m`, `oops-rhf-500` `RHF-50 'Deinosuchus'` `5.0 m`, `oops-rhf-750` `RHF-75 'Megalodon'` `7.5 m`) | [rhf/](file:///mnt/c/Program%20Files%20%28x86%29/Steam/steamapps/common/Kerbal%20Space%20Program/GameData/OOPS_Parts/Parts/rhf/) (source: [mods/OOPS_Parts/fairings/](file:///home/schau/code/ksp/mods/OOPS_Parts/fairings/), [ModuleOOPSHingedFairing.cs](file:///home/schau/code/ksp/mods/OOPS_Parts/plugin/ModuleOOPSHingedFairing.cs)) | Parametric `2/2/3/4`-petal OMLs with flush recessed `5/7/7/9`-knuckle `Ti-6Al-4V` piano hinges (`0 mm` closed protrusion), twin 2-body telescoping actuators, labyrinth thermal seam + cam latches, dual `2048×2048` Deferred-calibrated colocated atlases (`11` PNGs/tier), `B9PartSwitch` (`fairingHeight`: `7` discrete heights `1.2D`–`4.0D` `Short` through `Comically Long`; `finishSwitch`: `Starship TPS` / `ReStock White + TPS` / `ReStock White` clean / `Dark Thermal` / `Bare Stainless`; `payloadDeck`: `Truss Pedestal` / `Flat Bulkhead` / `Deploy Rail`), `OOPS_Parts.dll` (`ModuleOOPSHingedFairing`: live VAB/Flight/kRPC `Open Angle 10–90°`, VAB cutaway toggle, live payload auto-sizing decks, dynamic `4× ModuleCargoBay` occlusion + drag cube refresh), `CTT` tech nodes (`composites` / `exoticAlloys` / `aerospaceComposites` / `advAerospaceEngineering`), and `VABORGANIZER { organizerSubcategory = fairings }`. | Delete `GameData/OOPS_Parts/Parts/rhf/` and restart KSP. |
| 2026-12-21 | **Stock Big-S `Dark Thermal` Variant (`Squad` + `B9PartSwitch`)** — Adds matching staggered HRSI shuttle-tile `Dark Thermal` finish across all 5 stock Big-S parts (`wingShuttleDelta`, `wingShuttleStrake`, `wingShuttleElevon1`, `wingShuttleElevon2`, `wingShuttleRudder`) | [BigS_DarkThermal.cfg](file:///mnt/c/Program%20Files%20%28x86%29/Steam/steamapps/common/Kerbal%20Space%20Program/GameData/OOPS_Patches/BigS_DarkThermal.cfg) + `Textures/ShuttleWings_Dark.png` (repo mirror: [BigS_DarkThermal.cfg](file:///home/schau/code/ksp/mods/OOPS_Patches/GameData/BigS_DarkThermal.cfg)) | `:NEEDS[B9PartSwitch]:FINAL` adds `finishSwitch` (`Shuttle White` save-safe default / `Dark Thermal` swapping `ShuttleWings` -> `OOPS_Patches/Textures/ShuttleWings_Dark`), palette- and tile-scale-matched (`median RGB 49/50/52`, `Alpha 73`) to `OOPS_Parts` Big-S Wing Connectors. | Delete `GameData/OOPS_Patches/BigS_DarkThermal.cfg` and `GameData/OOPS_Patches/Textures/ShuttleWings_Dark.png`, then restart KSP. |
| 2026-12-21 | **MechJeb `Island Runway 27` Coordinates Fix (`MechJeb2`)** — Stock `LandingSites.cfg` duplicates `Island Runway 09` start/end coordinates on `Island Runway 27`, causing west-side approaches | [MechJeb_Island27Fix.cfg](file:///mnt/c/Program%20Files%20%28x86%29/Steam/steamapps/common/Kerbal%20Space%20Program/GameData/OOPS_Patches/MechJeb_Island27Fix.cfg) (repo mirror: [MechJeb_Island27Fix.cfg](file:///home/schau/code/ksp/mods/OOPS_Patches/GameData/MechJeb_Island27Fix.cfg)) | `@MechJeb2Landing:HAS[#id[MechJeb2DefaultLandingSites]]:NEEDS[MechJeb2]:AFTER[MechJeb2]` swaps `Island Runway 27` `start` to the east threshold (`-1.515980, -71.852408, 132`) and `end` to the west threshold (`-1.517306, -71.965488, 132`); also documents the pattern for adding future custom flat strips / Laythe beaches directly into MechJeb `Runways`. | Delete `GameData/OOPS_Patches/MechJeb_Island27Fix.cfg` and restart KSP. |
| 2026-12-20 | **OOPS Duna RealChute Preset (`RealChute`)** — `OOPS Duna Lander Combo 1.25m` | [OOPS_RealChutePresets.cfg](file:///mnt/c/Program%20Files%20%28x86%29/Steam/steamapps/common/Kerbal%20Space%20Program/GameData/OOPS_Patches/OOPS_RealChutePresets.cfg) | Adds `OOPS Duna Lander Combo 1.25m` preset (`Kevlar` drogue `12 -> 6 km` cut `1.2 km`, `Nylon` `50 m` main `5 -> 1.5 km`; post-`Ares 1` safe altitudes). | Delete `GameData/OOPS_Patches/OOPS_RealChutePresets.cfg`. |

## 2. Manually Installed / Local Mods
| Folder / File (`GameData/`) | Purpose | Install Method | Notes |
|---|---|---|---|
| `StockVolumetricClouds` (+ `EnvironmentalVisualEnhancements`, `Scatterer`, `StockScattererConfigs`) | Blackrack True Volumetric Clouds Release 5 (`2026-08-23` build: `EVE 3.2.2.0` + bundled `Scatterer` + configs) | Manual (Patreon) | Removed CKAN `EVE`/`Scatterer`/`BoulderCo`; do not reinstall EVE/Scatterer via CKAN |
| `SPVE` | SpacePotato's Volumetric Enhancements (V5 cirrus, auroras, hurricanes, supercells, fog, rings) | Manual | Paired with Blackrack Release 5; adds 17 extra volumetric layers on Kerbin |
| `Blackrack_TUFX.cfg` | Blackrack TUFX color-grading / post-processing profile | Manual (Patreon) | Companion profile for `TUFX` |
| `OOPS` | Custom OOPS agency flags (`OOPS/Flags/`) | Local | Career mission flags |
| `OOPS_Parts` | Custom 5-size `ALR` Articulated Landing Ring family (`0.625 m`–`3.75 m`) + `OOPS_Parts.dll` + 4-part `Big-S Wing Connector` family (`Parts/bigs_wings/`) + 2-part `Big-S Straight Elevon` family (`Parts/bigs_elevons/`) + 4-size `RHF` Reusable Hinged Fairing family (`Parts/rhf/`, `2.5 m`–`7.5 m`) | Local | Repo source in [mods/OOPS_Parts/](file:///home/schau/code/ksp/mods/OOPS_Parts/) (`blender/`, `wings/`, `elevons/`, `fairings/`, `plugin/`, `spec.md`, `renders/`) |
| `OOPS_Patches` | Local ModuleManager patches + `OOPS_PartBadges.dll` (see Section 1) | Local | Repo source in [mods/OOPS_Patches/](file:///home/schau/code/ksp/mods/OOPS_Patches/) (`GameData/`, `part_badges/`) |
| `Sigma` | Sigma Replacements config (`Sigma/Replacements/Settings.cfg`) | Manual | Local config |
| `MechJebUnlocked` | Unlocks all MechJeb2 modules from Career start | Manual / Local | Required for full FSW automation from Day 1 |

<!-- BEGIN CKAN -->
## 3. CKAN-Managed Mods (67 User-Selected)

Generated from `CKAN/registry.json` via `.venv/bin/python tools/export_mods.py` (excluding `40` auto-installed dependencies and `10` DLC/texture/config sub-packs).

### Automation, Flight & Telemetry
| Mod | CKAN ID | Version | Summary |
|---|---|---|---|
| **Kerbal Engineer Redux** | `KerbalEngineerRedux` | `1.1.9.5` | Reveals important statistics about your ship and its orbit during building and flight |
| **MechJeb 2** | `MechJeb2` | `2.15.4.1` | Anatid Robotics and Multiversal Mechatronics proudly presents the first flight assistant au… |
| **RasterPropMonitor** | `RasterPropMonitor` | `1:v1.1.0.1` | Modifies stock and some modded IVAs with functional props |
| **RealChute for Stock** | `RealChuteForStock` | `v1.4.10.1` | Gives stock/ReStock parachutes RealChute capabilities |
| **SCANsat** | `SCANsat` | `v22.3` | SCANsat: Real Scanning, Real Science, Warp Speed! |
| **Trajectories** | `Trajectories` | `v2.4.5.6` | The mod displays trajectory predictions, accounting for atmospheric drag, lift, etc. |
| **kRPC: Remote Procedure Call Server** | `kRPC` | `v0.9.0` | kRPC allows you to control the game from external programs. |

### Visuals & Audio
| Mod | CKAN ID | Version | Summary |
|---|---|---|---|
| **Chatterer** | `Chatterer` | `0.9.99` | A plugin for Kerbal Space Program which adds some SSTV, beeps, and nonsensical radio chatte… |
| **Chatterer Extended** | `ChattererExtended` | `0.6.2` | This add-on for the formidable "Chatterer" mod by Athlonic will currently add 625 new kerba… |
| **Deferred** | `Deferred` | `1.3.5.0` | Add deferred rendering to KSP |
| **Distant Object Enhancement /L** | `DistantObject` | `v2.2.1.8` | Visual enhancement mod that makes objects realistically visible over large distances |
| **Docking Port Sound FX** | `DockingPortSoundFX` | `v2.1.12` | Add docking sounds to stock docking ports! |
| **Firefly** | `Firefly` | `1.0.6` | A mod for Kerbal Space Program that enhances reentry and aerodynamic effects. |
| **Rocket Sound Enhancement** | `RocketSoundEnhancement` | `0.9.13` | Plugin for modders to add more detailed sound effects to the game, featuring a robust Layer… |
| **TUFX** | `TUFX` | `1.1.1` | Post-processing FX for KSP |
| **VaporCones2** | `VaporCones` | `1:1.1` | Adds Volumetric Vapor Cones to KSP |
| **Waterfall Core** | `Waterfall` | `0.11.0` | Core Waterfall plugin to drive engine effects, plus default effect templates. |
| **ZTheme** | `ZTheme` | `v1.2.2` | A (very cool) dark UI mod for KSP |

### Planets & Terrain
| Mod | CKAN ID | Version | Summary |
|---|---|---|---|
| **Minor Planets Expansion** | `MinorPlanetsExpansion` | `v1.1.1` | Official GitHub of Exo's Minor Planets Expansion, where indev features and full builds can… |
| **OuterParallax-MPE** | `OuterParallax-MPE` | `0.7.2` | Adds Parallax Continued configs for MPE with custom assets. |
| **OuterParallax-OPM** | `OuterParallax-OPM` | `0.7.2` | Adds Parallax Continued configs for OPM with custom assets. |
| **Outer Planets Mod** | `OuterPlanetsMod` | `2:2.2.12` | The Outer Planets Mod is a mod that expands the outer edges of the Kerbol system to create… |
| **Parallax Continued** | `ParallaxContinued` | `1.1.2` | A visual mod which overhauls the planet shaders and adds grass, forest, and other types of… |
| **Parallax Continued Lifeless Eve Patch** | `ParallaxContinued-Lifeless-Eve-Patch` | `1.0.0` | Removes the complex life and bubbles from Eve |

### Parts & Construction
| Mod | CKAN ID | Version | Summary |
|---|---|---|---|
| **Conformal Decals** | `ConformalDecals` | `0.4.2` | Add decals to any surface |
| **Cryogenic Engines** | `CryoEngines` | `1:2.0.8` | Provides new, very high efficiency engines in 1.25m, 2.5m and 3.75m size classes that burn… |
| **Cryo Tanks** | `CryoTanks` | `1.6.7` | Liquid Hydrogen fuel tanks and Liquid Hydrogen storage for most stock tanks |
| **Far Future Technologies** | `FarFutureTechnologies` | `1.4.2` | Adds far future but still more or less possible engine, power generation and resource parts. |
| **Heat Control** | `HeatControl` | `0.6.2` | New categories of heat radiator for your spacecraft |
| **Kerbal Attachment System** | `KAS` | `1.12` | KAS introduces new gameplay mechanics by adding winches, struts, and pipes. |
| **Kerbal Atomics** | `KerbalAtomics` | `1:1.3.4` | Provides several new and exciting nuclear engines to use in your game in many size classes… |
| **Mark IV Spaceplane System** | `MarkIVSpaceplaneSystem` | `3.2.1` | Large fuselage system for spaceplanes. |
| **Near Future Aeronautics** | `NearFutureAeronautics` | `2.1.2` | Advanced aerospace parts including intakes, propellers, jet/multimode/nuclear engines for g… |
| **Near Future Construction** | `NearFutureConstruction` | `1.3.3` | Structural components and truss segments for building deep space vessels and bases. |
| **Near Future Electrical** | `NearFutureElectrical` | `2.0.1` | Nuclear reactors, capacitors and more batteries that fit right in with stock |
| **Near Future Exploration** | `NearFutureExploration` | `1.1.3` | Expands probe selection with new cores, new probe bus parts, mini satellite parts and a lar… |
| **Near Future Launch Vehicles** | `NearFutureLaunchVehicles` | `2.2.2` | Large launch vehicle parts in the 5 and 7.5m size categories |
| **Near Future Propulsion** | `NearFuturePropulsion` | `1.3.6` | Advanced electric engines and two new fuel types in a fully developed stockalike aesthetic. |
| **Near Future Solar** | `NearFutureSolar` | `1.3.3` | New solar panels in a variety of sizes and types |
| **Near Future Spacecraft** | `NearFutureSpacecraft` | `1.4.6` | New command pods, control systems and engines for crewed spacecraft |
| **Planetside Exploration Technologies** | `PlanetsideExplorationTechnologies` | `1.0.2` | Surface base, MMSEV, & wind turbine parts |
| **ReStock** | `ReStock` | `1.5.1` | A community-built replacement for KSP's part models and textures. |
| **ReStock+** | `ReStockPlus` | `1.5.1` | A carefully curated set of new parts that fill gaping holes in the stock lineup, adding for… |
| **ReStock Extra - Rigid Legs** | `RestockRigidLegs` | `1.5.1` | A copy of the redone Restock legs with no suspension included |
| **Stockalike Station Parts Expansion Redux** | `StationPartsExpansionRedux` | `2.0.11` | A plethora of new station parts in several size classes. |

### Career, Gameplay & Life Support
| Mod | CKAN ID | Version | Summary |
|---|---|---|---|
| **Community Tech Tree** | `CommunityTechTree` | `1:3.4.5` | Community-developed tech tree extension, with support for many mods. |
| **Career Evolution Contract Pack** | `ContractConfigurator-CareerEvolution` | `1.3.3` | Contract Pack that takes the player from uncrewed launches like sounding rockets, to the fi… |
| **Contracts Window +** | `ContractsWindowPlus` | `9.4` | A new, more flexible contract monitoring window. |
| **FreeIva** | `FreeIva` | `0.2.20.2` | Get out of your seat in IVA and float around your ship |
| **Hide Empty Tech Tree Nodes** | `HideEmptyTechNodes` | `1.3.2` | Hides any tech tree nodes that don't have parts and reassigns parent-node connections so th… |
| **Probes Before Crew** | `ProbesBeforeCrew` | `3.3.2` | Tech tree overhaul that places probes before crew |
| **Ship Manifest** | `ShipManifest` | `6.0.8.0` | Manages Crew, Science, & Resources on a given vessel |
| **Snacks** | `Snacks` | `v1.29.0` | Add a simple life support system based on Snacks! |

### QoL, Physics & Fixes
| Mod | CKAN ID | Version | Summary |
|---|---|---|---|
| **Easy Vessel Switch (EVS)** | `EasyVesselSwitch` | `2.3` | The stock game doesn't offer a consistent model of the camera positioning when the active v… |
| **KSP Community Fixes** | `KSPCommunityFixes` | `1:1.41.1` | Fixes for stock bugs, also provides various QoL/UI improvements |
| **Kerbal Joint Reinforcement Continued** | `KerbalJointReinforcementContinued` | `v3.9.1.0` | KJR tightens up the joints between parts and adds some physics-adjusting parameters to make… |
| **Parking Brake** | `ParkingBrake` | `0.5.0.6` | KSP mod for stopping sliding of a vessel on a slope. |
| **QuickSearch** | `QuickSearch` | `1:3.3.1.3` | QuickSearch is a small plugin which adds an extension to the part search function on the ed… |
| **SmartStage** | `SmartStage` | `1:2.9.14.2` | SmartStage attempts to find optimal staging in VAB |
| **Tracking Station Evolved** | `TrackingStationEvolved` | `2:1.0.9.2` | An addon to improve the tracking station vessel selection list. |
| **VAB Organizer** | `VABOrganizer` | `1.2.0` | Small UI plugin that shows visual size tags on parts in the VAB as well as dividing the par… |
| **VAB Organizer - Munk's Configs** | `VABOrganizer-Munk` | `1.6` | Have you ever installed a popular mod, such as KAS, KIS, or TAC Life Support, and were frus… |

### Other User-Installed Mods
| Mod | CKAN ID | Version | Summary |
|---|---|---|---|
| **Community Category Kit** | `CommunityCategoryKit` | `v112.0.1` | Common parts categories for KSP mods |
| **EVAJetpackWaterfall** | `EVAJetpackWaterfall` | `v1.1` | add waterfall for kerbal's EVA jetpack! |
| **KSC Enhanced** | `KSCEnhanced` | `2.0.0` | An enhancement of the stock KSC |
| **Restock Waterfall Expansion** | `RestockWaterfallExpansion` | `3.1.0` | A customized version of Stock Waterfall Effects, Waterfall Restock, and Jet Sounds Continue… |
| **Speed Unit Annex** | `SpeedUnitAnnex` | `1.6.1` | Add (annex) some new speed unit and helpful values to the navball's top line, depending fro… |

<details>
<summary>Auto-installed dependencies (40) &amp; companion sub-packs (10)</summary>

- **Dependencies:** `B9PartSwitch`, `Benjee10-SharedAssets`, `ClickThroughBlocker`, `CommunityResourcePack`, `CommunityTerrainTexturePack`, `ContractConfigurator`, `ContractParser`, `CryoTanks-Core`, `CustomPreLaunchChecks`, `DeployableEngines`, `DistantObject-default`, `DynamicBatteryStorage`, `FireflyAPI`, `HabTechProps`, `Harmony2`, `KSPBurst-Lite`, `KSPTextureLoader`, `KerbalActuators`, `KerbalKonstructs`, `Kopernicus`, `ModularFlightIntegrator`, `ModuleManager`, `NearFutureElectrical-Core`, `NearFutureProps`, `NearFutureSolar-Core`, `OrdinaryKonstruction`, `OuterParallax`, `ProgressParser`, `RasterPropMonitor-Core`, `RealChute`, `RocketSoundEnhancement-Config-Default`, `Shabby`, `SpaceDust`, `SpaceTuxLibrary`, `StockalikeStructures`, `SystemHeat`, `ToolbarController`, `TundraSpaceCenter`, `VertexHeightOblateAdvanced`, `VertexMitchellNetravaliHeightMap`
- **Companion / DLC packs:** `BreakingGround-DLC`, `HUDReplacer`, `KSPBurst`, `KSPCommunityPartModules`, `MakingHistory-DLC`, `ParallaxContinued-Planet-Textures`, `ParallaxContinued-Scatter-Textures`, `ParallaxContinued-Terrain-Textures`, `StationPartsExpansionRedux-IVAs`, `Toolbar`
</details>
<!-- END CKAN -->
