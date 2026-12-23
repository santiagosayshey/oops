# RealChute Retirement & Migration Audit (OOPS Career Save)

- **Audit Date:** `2026-12-23` (Save UT `300,739,403 s` — `Y33 D292 00:43`)
- **KSP Root:** `/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program`
- **Installed Packages:** `RealChute` `v1.4.10.1` (`46` files) + `RealChuteForStock` `v1.4.10.1` (`5` files) via CKAN
- **Bottom Line:** **ZERO crewed vessels** carry native `RC_*` parts. Six uncrewed vessels (`Ares 1`, derelict `Artemis 3`, and `4× Ares 1 Debris`) carry native `RC.stack`/`RC.radial` parts and **will be deleted by KSP on load** unless resolved before uninstall. `Hestia 1` (`4` crew) carries `5` stock/ReStock chutes (`3× parachuteRadial`, `2× radialDrogue`) that were silently re-patched to `RealChuteModule` when `RealChuteForStock` re-wrote `RC_ReStockPatches.cfg` on `2026-12-21` — these revert safely to stock `ModuleParachute` upon uninstall, with physics-load PAW verification required.

---

## 1. Installed `GameData/RealChute/` Inventory

### 1.1 Native RealChute Parts (`4` parts)
All four native parts ship with `category = none` in their `.cfg` (RealChute's `RCToolbarManager` places them in a custom `Parachutes` sidebar tab). Currently, `OOPS_VABOrganizer.cfg` (`:FINAL`) and `OOPS_PartBadges.dll` promote all four into `Utility -> Parachutes`.

| Internal `name` (`.sfs`/`.craft`) | Title | Raw Tech (`ProbesBeforeCrew` Tech) | Raw Cat -> Live Cat | Mount / Attach | Procedural Sizes (`SIZE` presets) | Default Modules & Canopies | Used in Save / Crafts? |
|---|---|---|---|---|---|---|---|
| `RC_cone` (`RC.cone`) | RealChute Cone Chute | `start` (`survivability`) | `none` -> `Utility` | Top stack (`attachRules 1,0,0,1,0`) | `0.625m`, `0.625m tank`, `1.25m`, `1.25m tank`, `2.5m` | `RealChuteModule` (single triple-canopy `50 m` Nylon Main), `ProceduralChute`, `ModuleCargoPart` (`1000 L`) | **0** vessels, **0** crafts |
| `RC_cone_double` (`RC.cone.double`) | RealChute Cone Double Chute | `specializedControl` (`specializedControl`) | `none` -> `Utility` | Top stack (`attachRules 1,0,0,1,0`) | `0.625m`, `0.625m tank`, `1.25m`, `1.25m tank`, `2.5m` | `RealChuteModule` (`secondaryChute = true`: `50 m` Nylon Main + `6 m` Kevlar Drogue), `ProceduralChute`, `ModuleCargoPart` (`1000 L`) | **0** vessels, **0** crafts |
| `RC_radial` (`RC.radial`) | RealChute Radial Chute | `survivability` (`enhancedSurvivability`) | `none` -> `Utility` | Radial surface (`attachRules 0,1,0,0,0`) | `Radial 1` (`0.5×`), `Radial 2` (`1.0×`), `Radial 3` (`1.5×`) | `RealChuteModule` (single `30 m` Nylon Main), `ProceduralChute`, `ModuleCargoPart` (`700 L`) | **4** debris vessels, **9** active `.craft` |
| `RC_stack` (`RC.stack`) | RealChute Stack Chute | `specializedControl` (`specializedControl`) | `none` -> `Utility` | Inline stack (`attachRules 1,0,1,1,0`) | `0.625m`, `0.625m tank`, `1.25m`, `1.25m tank`, `2.5m` | `RealChuteModule` (`secondaryChute = true`: dual `36 m` Mains or Main+Drogue Combo), `ProceduralChute`, `ModuleCargoPart` (`1000 L`), + `ModuleFreeIva` pass-through | **2** uncrewed vessels, **21** active `.craft` |

*Notes:* `RealChute` also installs `Agencies/Agents.cfg` (defining `RealChute` and `Wenkel Corporation`), `Materials/ParachuteMaterials.cfg` (`Silk`, `Nylon`, `Kevlar`), `Materials/TextureLibrary.cfg`, `Presets/RealChutePresets.cfg`, `Plugins/RealChute.dll`, `Plugins/PluginData/{Presets.cfg,RealChute_Settings.cfg}` (`autoArm = True`, `mustBeEngineer = True`, `requireChargeToDeploy = True`), and `Subcategories/parachutes.cfg`.

### 1.2 ModuleManager Patches in `GameData/RealChute/Patches/` (CRITICAL FINDING)

| File | Timestamp | Status | Exact Patch Effect |
|---|---|---|---|
| `RC_ReStockPatches.cfg` | `2026-12-21 16:44` | **ACTIVE** (re-created by CKAN `RealChuteForStock`!) | `@PART[parachuteDrogue\|parachuteLarge\|parachuteSingle\|parachuteRadial\|radialDrogue]:AFTER[000_ReStock]:NEEDS[RealChute,ReStock]` — sets `@category = none`, **deletes** `!MODULE[ModuleParachute]{}`, `!MODULE[ModuleDragModifier]{}` (×2), `!DRAG_CUBE{}`, and **injects** `RealChuteModule` + `ProceduralChute`. |
| `RC_ReStockPatches.cfg.disabled` | `2026-12-13 02:40` | Inactive (byte-identical to `.cfg`) | Original `2026-12-13` manual disable recorded in `MODS.md` — bypassed when CKAN re-wrote the `.cfg` file on `2026-12-21`. |
| `RC_StockPatches.cfg` | `2026-12-21 16:44` | **ACTIVE** (skipped at runtime due to `:NEEDS[RealChute,!ReStock]`) | Same stock replacement for non-ReStock installs. |
| `RC_StockPatches.cfg.disabled` | `2026-12-13 02:40` | Inactive (byte-identical to `.cfg`) | Original `2026-12-13` manual disable. |
| `RC_StockTextureLibrary.cfg` | `2026-12-21 16:44` | Active | Defines `TEXTURE_LIBRARY` (`StockReplacement`) for stock chute meshes. |
| `RC_VABOPatches.cfg` | `2026-12-21 16:44` | Active (overridden by `OOPS_VABOrganizer.cfg :FINAL`) | Sets `VABORGANIZER` subcategories (`coneChutes`/`radialChutes`) on the 5 stock chutes. |

### 1.3 Compiled `ModuleManager.ConfigCache` Ground Truth
Inspection of `GameData/ModuleManager.ConfigCache` (`2026-12-23 11:09`) confirms:
- **Parts with `RealChuteModule` + `ProceduralChute`: `9`** (`RC_cone`, `RC_cone_double`, `RC_radial`, `RC_stack`, `parachuteSingle`, `parachuteLarge`, `parachuteDrogue`, `parachuteRadial`, `radialDrogue`).
- **Parts with stock `ModuleParachute`: `0`** (100% of stock/ReStock chutes are currently converted to RealChute!).
- **Parts with `RealChuteFAR`: `0`** (`FerramAerospaceResearch` is not installed).

### 1.4 Other `GameData/` Mods & CKAN Dependencies Referencing RealChute
- **CKAN Reverse Dependencies:** **None.** Only `RealChuteForStock` depends on `RealChute` (and `RealChute` recommends `RealChuteForStock`). No other installed mod requires either package.
- **External `GameData/` configs:**
  - `ReStock/Compatibility/RealChute.cfg` — `:NEEDS[RealChute]:AFTER[ReStock]` patches animation/cap names on the 5 stock chutes. Auto-disables cleanly **only if `GameData/RealChute/` directory is completely removed** (see Section 5 empty-folder trap).
  - `FreeIva/RealChute.cfg` — `@PART[RC_stack]:HAS[!MODULE[ModuleFreeIva]]:FOR[FreeIva]` adds pass-through IVA tunnel to `RC_stack`. Harmless no-op once `RC_stack` is gone.
  - `ProbesBeforeCrew/Mod Support/ZsRealChutePatch.cfg` — `:AFTER[RealChute]:NEEDS[CommunityTechTree]` tech-tree placement for `RC_*`. Harmless no-op once `RealChute` is gone.
  - `001_ToolbarControl/PluginData/ToolbarControl.cfg` (L110–111) — stale toolbar button registration for `RealChute Settings` (harmless).
  - `OOPS_Patches/OOPS_RealChutePresets.cfg` — OOPS custom RealChute presets (**delete on uninstall**).
  - `OOPS_Patches/OOPS_VABOrganizer.cfg` (L359–369) — promotes `RC_*` to `Utility -> parachutes` (**clean up on uninstall**).
  - `OOPS_Patches/Plugins/OOPS_PartBadges.dll` — runtime `RestoreRealChuteUtilityCategory()` and `RemoveRealChuteTabDeferred()` hooks (**harmless no-op, clean up and rebuild**).

---

## 2. `saves/OOPS/persistent.sfs` Full Scan

Scanned all **`126` vessels** (`Probe: 15`, `Relay: 20`, `Station: 2`, `Ship: 5`, `Flag: 5`, `DeployedSciencePart: 22`, `DeployedScienceController: 4`, `Debris: 23`, `Lander: 1`, `SpaceObject: 29`), plus all `SCENARIO`, `CONTRACTS`, `Tech`, `PartUpgrades`, `ModuleInventoryPart` cargo slots, and raw text (`43` raw regex hits total; `0` `RealChuteFAR` hits; `0` `Wenkel` hits; `0` stowed `RC_*` cargo items).

### 2.1 Vessels with RealChute Parts or Modules (`7` of `126` vessels)

| Vessel Name | Type | Situation | Body / Orbit | Crew | Exact Chute Parts & Counts | Native `RC_*`? | Saved Config / Role | Uninstall Risk |
|---|---|---|---|---:|---|---|---|---|
| **`Hestia 1`** | `Station` | `ORBITING` | Kerbin `151.0 × 146.1 km, 0.1°` | **4** (Leested, Jouki, Lagergee, Munbro) | `3× parachuteRadial`, `2× radialDrogue` (attached to docked empty `mk1-3pod` lifeboat `[24]`) | **NO** (stock/ReStock parts patched by `RealChuteForStock`) | `RealChuteModule` + `ProceduralChute` (`initiated = False`, `caseId = -1`; stock ReStock defaults: `41.3 m` Nylon `0.04 atm -> 1.0 km`, `7.7 m` Kevlar `0.02 atm -> 2.5 km`) | **SAFE MM FALLBACK** (vessel loads intact; modules revert to stock `ModuleParachute`; verify PAW in physics!) |
| **`Ares 1`** | `Probe` | `ESCAPING` | Sun `19.96 × 19.45 Gm, 0.1°` | `0` | `1× RC.stack` (`0.625 m tank`, `16` parts total) | **YES** | Combo (`caseId=3`): `11.5 m` Nylon Main (`900 -> 700 m`) + `0.8 m` Kevlar Drogue (`30 km -> 2.5 km`, cut `1 km`). `0/90 LF`, `0/110 Ox`, stores `magnetometer@DunaInSpaceLow` + `Landed on Duna` stamp. | **VESSEL DELETION RISK** — KSP will delete `Ares 1` on load unless retired or migrated first! |
| **`Artemis 3`** | `Ship` | `ORBITING` | Kerbin `487.9 × 85.3 km, 1.3°` | `0` | `1× RC.stack` (`1.25 m tank`, `6` parts total: `command-25-1`, `2× ScienceBox`, `mediumDishAntenna`, `RC.stack`, `dockingPort2`) | **YES** | Combo (`caseId=3`, `presetId=12`): `63.6 m` Nylon Main (`900 -> 700 m`) + `4.2 m` Kevlar Drogue (`30 km -> 2.5 km`, cut `1 km`). Evacuated derelict `Athena 2` hulk (`0` science, no heat shield/SM). | **VESSEL DELETION RISK** — terminate cleanly in Tracking Station before uninstall. |
| **`Ares 1 Debris`** (×2) | `Debris` | `LANDED` | Duna (`-0.246°, -116.624°`) | `0` | `1× RC.radial` each (`uid 3296613244`, `241122950`) | **YES** | Duna Main (`caseId=0`, `presetId=9`): `51.5 m` Nylon (`25 km -> 700 m`), torn off at Mach 3. | **VESSEL DELETION RISK** — terminate in Tracking Station before uninstall. |
| **`Ares 1 Debris`** (×2) | `Debris` | `LANDED` | Duna (`-0.246°, -116.624°`) | `0` | `1× RC.radial` each (`uid 1426296146`, `1024274976`) | **YES** | Duna Drogue (`caseId=1`, `presetId=10`): `3.5 m` Kevlar (`30 km -> 2.5 km`), torn off at Mach 3. | **VESSEL DELETION RISK** — terminate in Tracking Station before uninstall. |

*Also noted (safe stock chutes only):* `Artemis 2` (`Ship`, `LANDED` on Mun, `0` crew) carries `4× parachuteRadial` + `2× radialDrogue` still holding pure stock `ModuleParachute` (never loaded in physics after `2026-12-21`). Three landed Mun/Minmus `CargoStorageUnit` debris vessels hold EVA chutes only (`evaChute`).

### 2.2 Non-Vessel Sections of `persistent.sfs` (`8` structured hits)

| Section | Line(s) | Exact Reference | Uninstall Risk & Handling |
|---|---|---|---|
| `SCENARIO[ResearchAndDevelopment]` -> `Tech[survivability]` | L1070 / L1090 | `part = RC.cone` | **Harmless.** KSP ignores unknown purchased part names in `Tech` nodes without error. |
| `SCENARIO[ResearchAndDevelopment]` -> `Tech[enhancedSurvivability]` | L1195 / L1205 | `part = RC.radial` | **Harmless.** |
| `SCENARIO[ResearchAndDevelopment]` -> `Tech[specializedControl]` | L1710 / L1733–1734 | `part = RC.cone.double`, `part = RC.stack` | **Harmless.** |
| `SCENARIO[ContractSystem]` -> `CONTRACTS` -> `CONTRACT[VesselRepairContract]` | L9492 / L9500–9501 | `state = Offered`, `agent = RealChute`, `agentName = RealChute`, `guid = c5dc794f-4150-4261-9c76-8ddea637a42d` (`Damaged Kerbin CSS-X Satellite VW2D-N`) | **Low risk (Offered, NOT Active).** Decline or let expire in Mission Control before uninstall to prevent missing-`AGENT` fallback warnings in `ContractSystem`. |
| `SCENARIO[PartUpgradeManager]` | — | `0` matches | Clean. |
| `GAME/LoaderInfo` & `_modVersions` | L22, L434771, L434774 | `RealChute v1.4.9815.42732 / v1.4.10.1 = True`, `RealChute = True` | **Harmless metadata** (auto-refreshed by KSP on next save). |

---

## 3. Saved `.craft` & Subassembly Scan

Scanned **`126` active `.craft` files** (`93` VAB, `7` SPH, `26` Subassemblies) plus `14` `.craft.original` backup files:
- **`27` active `.craft` files** contain RealChute parts/modules (`21` VAB, `2` SPH, `4` Subassemblies; `26` use native `RC.stack`/`RC.radial` only, `1` — `VAB/Ares 3.craft` — uses both native `RC.radial` AND `RealChuteModule`-patched stock `parachuteSingle`).
- **`5` `.craft.original` backups** contain RealChute (`VAB/Ares 3.craft.original`, `SPH/Helios 2.craft.original`, `Subassemblies/{Athena 2,Athena 3,Titan 1}.craft.original`).
- **`31` active `.craft` files** (`29` VAB, `0` SPH, `2` Subassemblies) carry stock/ReStock chutes saved with pure `ModuleParachute` (pre-`RealChuteForStock`) and load cleanly after uninstall.
- **`0` files** use `RC.cone` or `RC.cone.double`.

### 3.1 Active Fleet Craft & Subassemblies Requiring Migration (`9` files)

| Location / File | Ship | Modified | Parts | Chute Parts & Counts | Role / Mount / Size / Config | Preset Match / Notes |
|---|---|---|---:|---|---|---|
| `VAB/Athena 3.craft` | `Athena 3` | `2026-12-20 01:46` | 32 | `1× RC.stack` | **Combo** · Inline `1.25 m tank` · Kerbin (`63.6 m` Nylon `900->700 m` + `4.2 m` Kevlar `30k->2.5k m` cut `1k m`) | Active Gen-2 CSM (`5.88 t` CM); requires `FreeIva` pass-through under `dockingPort2`. |
| `Subassemblies/Athena 3.craft` | `Athena 3` | `2026-12-22 22:08` | 32 | `1× RC.stack` | Identical to `VAB/Athena 3.craft` | Active Gen-2 CSM subassembly (also `Athena 3.craft.original`). |
| `VAB/Titan 2.craft` | `Titan 2` | `2026-12-22 10:19` | 87 | `8× RC.radial` (`4×` Main + `4×` Drogue) | **Main** (`4×` Radial 2, `70 m` Nylon `2.5k->1.2k m`) + **Drogue** (`4×` Radial 2, `12 m` Kevlar `8k->4.5k m` cut `1.2k m`) · Kerbin | Active Gen-2 `5.0 m` SHLV recoverable S2 (`22.7–27.5 t`, `5.1–5.4 m/s` splashdown). |
| `Subassemblies/Titan 2.craft` | `Titan 2` | `2026-12-22 02:12` | 87 | `8× RC.radial` (`4×` Main + `4×` Drogue) | Identical to `VAB/Titan 2.craft` | Active Gen-2 SHLV subassembly. |
| `VAB/Ares 3.craft` | `Ares 3` | `2026-12-22 16:39` | 63 | `2× RC.radial` + `1× parachuteSingle` *(patched `RealChuteModule`)* | **Duna Radial Main** (`2×` Radial 2, `22.4 m` Nylon `10k->1.2k m`, `OOPS Duna Lander Main (Radial)` variant) + **Stock `Mk16`** (`20.8 m` Nylon `0.04 atm->1k m`, safe MM fallback) | Active Gen-2 Duna sample-return design (`5.8 t` Duna descent / `0.64 t` Kerbin capsule). Replace `2× RC.radial`; `parachuteSingle` reverts cleanly. |
| `VAB/Orion 3 FT-1.craft` | `Orion 3 FT-1` | `2026-12-22 12:44` | 115 | `1× RC.stack` | Identical to `Athena 3` Combo | Recent `Kronos 1` + `Athena 3` + `Phoebe 3` flight stack. |
| `VAB/Athena 3 FT-1.craft` | `Athena 3 FT-1` | `2026-12-22 01:48` | 120 | `8× RC.radial` + `1× RC.stack` | `Titan 2` S2 recovery (`4+4` Radial 2) + `Athena 3` Combo (`1.25 m tank`) | Recent `Titan 2` + `Athena 3` qualification stack. |
| `SPH/Helios 2 M1.craft` | `Helios 2 M1` | `2026-12-23 15:17` | 140 | `2× RC.radial` + `1× RC.stack` | **Drag** (`2×` Radial 2, `13.9 m` Kevlar, `deployOnGround=True`, `cutSpeed=5 m/s`, `OOPS Helios 2 Drag Chute` variant) + **Combo** (`1.25 m tank`, `70 m` Nylon + `16.6 m` Kevlar on `M1 Payload 2`) | Recent mission stack (same build also saved as `SPH/Auto-Saved Ship.craft`, `2026-12-23 15:21`). |
| `SPH/Helios 2.craft` *(status note)* | `Helios 2` | `2026-12-23 16:43` | 79 | **0** *(already stripped!)* | Previously carried `2× RC.radial` Drag chutes (preserved in `SPH/Helios 2.craft.original`, `81` parts). | Ready to receive new `OOPS_Parts` Radial Drag Chutes once built! |

### 3.2 Older / Archived Craft & Subassemblies with RealChute (`18` active `.craft` + `5` `.craft.original`)

| Location / File | Modified | Parts | Chute Parts | Role / Size / Canopy Summary |
|---|---|---:|---|---|
| `VAB/Ares 1.craft` | `2026-12-13` | 88 | `1× RC.stack`, `4× RC.radial` | `0.625 m tank` Kerbin Combo (`11.5 m` / `0.8 m`) + `2×` Duna Radial 2 Main (`51.5 m`) + `2×` Duna Radial 2 Drogue (`3.5 m`, `mustGoDown=False`) |
| `VAB/Ares 3 Lander.craft` | `2026-12-20` | 26 | `2× RC.stack` | `2× 1.25 m tank` Combos (`OOPS Duna Lander Combo 1.25m` `12 m`/`50 m` + Kerbin `3.5 m`/`32 m`) |
| `VAB/Artemis 3.craft` | `2026-12-19` | 127 | `1× RC.stack` | `1.25 m tank` Kerbin Combo (`Athena 2` standard: `63.6 m` / `4.2 m`) |
| `VAB/Athena 2.craft` & `Subassemblies/Athena 2.craft` | `12-13` / `12-21` | 43 | `1× RC.stack` | `1.25 m tank` Kerbin Combo (`63.6 m` / `4.2 m`) |
| `VAB/Athena FT-1.craft` & `Athena FT-2.craft` | `2026-12-13` | 14 | `1× RC.stack` | `1.25 m tank` Kerbin Combo (`70 m` / `6.7–6.9 m`) |
| `VAB/Hermes 4.craft` | `2026-12-19` | 78 | `1× RC.stack` | `1.25 m tank` Kerbin Combo (`63.6 m` / `4.2 m`) |
| `VAB/Hestia Expedition 4.craft` & `5.craft` | `12-13` / `12-15` | 79 / 74 | `1× RC.stack` | `1.25 m tank` Kerbin Combo (`63.6 m` / `4.2 m`) |
| `VAB/Orion 1.craft`, `2.craft`, `3.craft` | `12-14`..`19` | 125–131 | `1× RC.stack` | `1.25 m tank` Kerbin Combo (`63.6 m` / `4.2 m`) |
| `VAB/Phoebe 3 FT-2.craft` | `2026-12-18` | 83 | `1× RC.stack` | `1.25 m tank` Double Main (`2× 36 m` Nylon, stock RC default) |
| `VAB/Titan 1.craft`, `Titan 1 FT-1.craft`, `Subassemblies/Titan 1.craft` | `12-19` / `12-21` | 67–91 | `8× RC.radial` | `4×` Main (`70 m` Nylon) + `4×` Drogue (`12 m` Kevlar), Radial 2 |
| `VAB/Untitled Space Craft.craft` | `2026-12-14` | 122 | `1× RC.stack` | `1.25 m tank` Kerbin Combo (`63.6 m` / `4.2 m`) |
| `SPH/Auto-Saved Ship.craft` | `2026-12-23` | 140 | `2× RC.radial`, `1× RC.stack` | Duplicate of `Helios 2 M1.craft` |
| *Backup `.craft.original` files (`5`)* | `12-21`..`22` | — | — | `VAB/Ares 3.craft.original` (`2× RC.stack`), `SPH/Helios 2.craft.original` (`2× RC.radial`), `Subassemblies/{Athena 2,Athena 3,Titan 1}.craft.original` |

### 3.3 Stock-Chute-Only Craft (`31` files — 100% Safe)
- **VAB (`29`):** `Artemis 1–2`, `Athena 1`, `Boreas 1–3`, `Castor 0–8`, `Hermes 2`, `Hestia Crew 1`, `Hestia Exp 1–2`, `Hestia Expedition 3`, `Icarus 2–7`, `Selene 1, 4, 5` (all saved with pure `ModuleParachute` on `parachuteSingle` / `parachuteRadial` / `radialDrogue`).
- **Subassemblies (`2`):** `Athena 1.craft`, `Gemini CSM.craft`.

---

## 4. Repository Scan (`54` files, `410` matches)

### 4.1 Active FSW, Fleet, Tooling, Mission Control & Patch Code (`15` files — Update on Migration)

| File | Hits | Line Numbers | What Needs Updating |
|---|---:|---|---|
| [fsw/specs.py](file:///home/schau/code/ksp/fsw/specs.py) | 6 | L402, L446, L517, L606, L613, L659 | Replace `"RC.radial"` (`TITAN_2_S2`, `ARES_3_DESCENT`, `HELIOS_2`) and `"RC.stack"` (`ATHENA_3_CM`, `M1_PAYLOAD_2_CAPSULE`) with new `OOPS_Parts` chute part names. |
| [fsw/fleet/helios2.py](file:///home/schau/code/ksp/fsw/fleet/helios2.py) | 1 | L227 | Replace `DRAG_CHUTE_PARTS = ("RC.radial",)` with new `OOPS_Parts` radial drag chute part name. |
| [fsw/reentry.py](file:///home/schau/code/ksp/fsw/reentry.py) | 28 | L890–893, L913–914, L974–979, L1016–1017, L1026–1032, L1045–1046, L1058–1092, L1105–1116, L1136 | Remove `_is_realchute`, `_realchute_cfg_trigger_alts`, `_realchute_max_trigger_alt_m`, `_has_high_alt_realchute_trigger`, and `RealChuteModule` `ActionDeploy`/`GUIDeploy` fallbacks; simplify `_deploy_altitude_m` and `_arm_parachute` to pure stock `ModuleParachute` (note: keep `fsw/reentry.py` rule-3 clean and get operator sign-off before editing proven wrappers). |
| [fsw/phases.py](file:///home/schau/code/ksp/fsw/phases.py) | 4 | L15, L1699, L1713, L1716 | Remove `_has_high_alt_realchute_trigger` import & high-alt RealChute deferral branch once all chutes use native stock safe-speed deployment. |
| [fsw/aircraft.py](file:///home/schau/code/ksp/fsw/aircraft.py) | 6 | L1173–1176, L1223, L1257, L1266 | Remove `RealChuteModule`/`ProceduralChute` field/config heuristics in `_is_drag_chute()` and `RealChuteModule` fallback in `_deploy_drag_chutes()`. |
| [fsw/craft.py](file:///home/schau/code/ksp/fsw/craft.py) | 2 | L1098, L1110 | Update docstrings (`stock/RealChute` -> `stock`). |
| [tools/inspect_craft.py](file:///home/schau/code/ksp/tools/inspect_craft.py) | 18 | L210–211, L340–349, L390, L867–893, L991–994, L1116, L1384, L1447, L1543–1545 | Retire `_parse_realchute()` / `_audit_realchutes()` (or replace with stock `ModuleParachute` Duna pressure / safe-deploy audit for `OOPS_Parts` chutes). |
| [tools/parts.py](file:///home/schau/code/ksp/tools/parts.py) | 6 | L212, L278–279, L310, L319, L441 | Remove `is_realchute` flag / `RealChuteModule` branch. |
| [tools/export_mods.py](file:///home/schau/code/ksp/tools/export_mods.py) | 1 | L46 | Remove `"RealChute"`, `"RealChuteForStock"` from category allowlist; re-run after CKAN uninstall. |
| [tools/session_brief.py](file:///home/schau/code/ksp/tools/session_brief.py) | 1 | L50 | Historical description of `athena_3_ft1.py` (optional leave-as-is). |
| [mc/server/smoke_test.py](file:///home/schau/code/ksp/mc/server/smoke_test.py) | 1 | L430 | Update mock `inspect_craft` fixture if `"realchute"` key is removed from `inspect_craft.py`. |
| [mods/OOPS_Patches/GameData/OOPS_RealChutePresets.cfg](file:///home/schau/code/ksp/mods/OOPS_Patches/GameData/OOPS_RealChutePresets.cfg) | 6 | L1, L3, L9, L72, L111, L150 | **Delete** (and delete live copy in `GameData/OOPS_Patches/`). |
| [mods/OOPS_Patches/GameData/OOPS_VABOrganizer.cfg](file:///home/schau/code/ksp/mods/OOPS_Patches/GameData/OOPS_VABOrganizer.cfg) | 5 | L7, L11, L359–360, L368 | Remove `@PART[RC_cone\|RC_cone_double\|RC_radial\|RC_stack]:FINAL`, remove stale `SDHI_ParaDock_1_ClampOTron`, update header comments, ensure `OOPS_Parts` chutes map to `parachutes`. |
| [mods/OOPS_Patches/part_badges/OOPSModBadgesAddon.cs](file:///home/schau/code/ksp/mods/OOPS_Patches/part_badges/OOPSModBadgesAddon.cs) | 17 | L44–52, L106–141, L154–212 | Remove `RestoreRealChuteUtilityCategory()`, `HasRealChuteModule()`, and `RemoveRealChuteTabDeferred()` / `TryRemoveRealChuteParachutesTab()`, then rebuild `OOPS_PartBadges.dll`. |
| [mods/OOPS_Patches/part_badges/ModRegistry.cs](file:///home/schau/code/ksp/mods/OOPS_Patches/part_badges/ModRegistry.cs) | 1 | L69 | Remove `"RealChute"` entry from mod badge registry. |

### 4.2 Unit Tests (`4` files, `90` matches — Update with FSW Cleanup)
- [tests/test_fsw.py](file:///home/schau/code/ksp/tests/test_fsw.py) (`36` hits: L198–308, L641–643, L2129–2230)
- [tests/test_phases.py](file:///home/schau/code/ksp/tests/test_phases.py) (`17` hits: L309, L1113, L1372–1443, L1785, L1888, L2080, L2123–2157)
- [tests/test_spaceplane.py](file:///home/schau/code/ksp/tests/test_spaceplane.py) (`31` hits: L604, L632, L947–1031, L1184–1232, L1787–1797, L1885)
- [tests/test_tools.py](file:///home/schau/code/ksp/tests/test_tools.py) (`6` hits: L657–702)

### 4.3 Active Docs, Blueprints & Skills (`12` files, `106` matches)
- [docs/reference/fleet.md](file:///home/schau/code/ksp/docs/reference/fleet.md) (L23 `Athena 3`, L26 `Helios 2` — also L14 `Titan 2` prose)
- [MODS.md](file:///home/schau/code/ksp/MODS.md) (L11, L18–19, L26, L51, L143)
- [HANDOFF.md](file:///home/schau/code/ksp/HANDOFF.md) (L8, L29–30)
- [README.md](file:///home/schau/code/ksp/README.md) (L85)
- [.agents/skills/ksp-reference/SKILL.md](file:///home/schau/code/ksp/.agents/skills/ksp-reference/SKILL.md) (L46, L50, L55 — retire RealChute UI/pre-arm traps once uninstalled)
- Active blueprints (`7` files):
  - [docs/blueprints/ares_3.json](file:///home/schau/code/ksp/docs/blueprints/ares_3.json) (`24` hits: L38–197, L1293–1431)
  - [docs/blueprints/athena_3.json](file:///home/schau/code/ksp/docs/blueprints/athena_3.json) (`6` hits: L26–27, L201–245)
  - [docs/blueprints/odysseus_1.json](file:///home/schau/code/ksp/docs/blueprints/odysseus_1.json) (`26` hits: L50–418)
  - [docs/blueprints/persephone_1.json](file:///home/schau/code/ksp/docs/blueprints/persephone_1.json) (`7` hits: L830–1313)
  - [docs/blueprints/titan_1.json](file:///home/schau/code/ksp/docs/blueprints/titan_1.json) (`22` hits: L7, L800–1095)
  - [docs/blueprints/bas/DESIGN.md](file:///home/schau/code/ksp/docs/blueprints/bas/DESIGN.md) (`3` hits: L93, L103, L111 — `Athena 3` FreeIva dock path)
  - [docs/reports/duna_ike_landing_survey.md](file:///home/schau/code/ksp/docs/reports/duna_ike_landing_survey.md) (`2` hits: L15, L86)

### 4.4 Historical / Archived Missions, Blueprints & Reports (`23` files, `112` matches — Leave as Historical Record)
- `missions/archive/` (`14` scripts, `54` hits): `ares_1.py` (`15`), `phoebe_3_ft2.py` (`11`), `athena_ft_1.py` (`4`), `athena_ft_2.py` (`4`), `hestia_exp_4.py` (`3`), `titan_1_ft_1.py` (`3`), `artemis_3.py` (`2`), `hermes_4.py` (`2`), `hestia_exp_5.py` (`2`), `orion_1.py` (`2`), `orion_2.py` (`2`), `orion_3.py` (`2`), `artemis_3_phoebe.py` (`1`), `orion_3_phoebe.py` (`1`).
- `missions/*/report.md` (`3` files, `7` hits): `helios_2_m1/report.md` (`4`), `ares_3/report.md` (`2`), `orion_3_ft1/report.md` (`1`).
- `docs/blueprints/archive/` (`3` files, `37` hits): `phoebe_duna_p.json` (`17`), `ares_3_return_pod.json` (`15`), `artemis_2_sls.json` (`5`).
- `reports/` (`3` files, `14` hits): `ares_1.md` (`6`), `orion_1.md` (`4`), `orion_2.md` (`4`).

---

## 5. Hardcore-Save-Safe Migration & Uninstall Checklist

### 5.1 Risk Classification Summary

| Category | Targets | Risk Level | Behavior on Uninstall |
|---|---|---|---|
| **Native `RC.*` parts on live vessels** | `Ares 1` (`1× RC.stack`), `Artemis 3` (`1× RC.stack`), `4× Ares 1 Debris` (`1× RC.radial` each) | **CRITICAL — VESSEL DELETION** | KSP permanently deletes any vessel with an unknown part name on save load. Zero crew at risk, but `Ares 1` would be permanently lost unless explicitly retired or migrated. |
| **Patched stock/ReStock chutes on live vessels** | `Hestia 1` (`4` crew — `3× parachuteRadial`, `2× radialDrogue` on docked `mk1-3pod` lifeboat) | **LOW — SAFE MM FALLBACK** | Parts remain in `PartLoader`; KSP strips unknown `RealChuteModule`/`ProceduralChute` and restores stock `ModuleParachute` defaults (`STOWED`). Must verify PAW in physics before trusting lifeboat. |
| **Leftover `GameData/RealChute/` folder** | Untracked `.cfg.disabled` & `PluginData/` left by CKAN | **HIGH — SILENT MM BUG** | ModuleManager treats *any* existing `GameData/RealChute/` directory as satisfying `:NEEDS[RealChute]`, causing `ReStock/Compatibility/RealChute.cfg` to keep firing! **Must `rm -rf GameData/RealChute/`.** |
| **Offered `RealChute` contract** | `VesselRepairContract` (`guid c5dc794f-...`, `state = Offered`) | **LOW** | Missing `AGENT[RealChute]` falls back or drops; decline/expire beforehand for clean logs. |
| **Saved `.craft` / Subassemblies with `RC.*`** | `9` active fleet files + `18` archived `.craft` | **MEDIUM — EDITOR LOAD BLOCK** | KSP refuses to load any `.craft` referencing missing `RC.stack`/`RC.radial` (`"locked or invalid parts"`). Migrate active fleet crafts *before* or *immediately after* installing replacement `OOPS_Parts` chutes. |

### 5.2 Exact Ordered Execution Steps

1. **Full Offline Backup (Mandatory Pre-Gate):**
   - Archive `saves/OOPS/` and `CKAN/` to `/home/schau/ksp_backups/oops_pre_realchute_removal_YYYY-MM-DD.tar.gz` before touching KSP or CKAN.
2. **Build & Install Custom `OOPS_Parts` Stock-API Parachute Family (First):**
   - Ship the new `OOPS_Parts` single-chute family (`GameData/OOPS_Parts/Parts/parachutes/` + LED controller in `OOPS_Parts.dll`) and verify every part in VAB/SPH + test drops before removing RealChute so active fleet crafts can be swapped in one clean pass.
3. **Resolve Live Vessels & Offered Contract in KSP (While RealChute Is Still Installed):**
   - **Tracking Station -> Terminate (`5` vessels):**
     - `Artemis 3` (derelict evacuated `Athena 2` hulk, `0` crew, `0` science).
     - All `4× Ares 1 Debris` landed on Duna (`RC.radial` fragments).
   - **Operator Decision on `Ares 1` (`1× RC.stack`, heliocentric Sun orbit, `0` fuel, `0` crew, historic `Landed on Duna` stamp):**
     - *Option A (Recommended clean hardcore):* Terminate `Ares 1` in Tracking Station (`Ares 3` already completed full Duna sample return; `Ares 1` is out of fuel in solar orbit).
     - *Option B (Museum preservation):* Keep `Ares 1` by swapping its `RC.stack` part node to the new `OOPS_Parts` `0.625 m` inline main chute only if operator explicitly approves save-file part substitution for a retiring mod.
   - **Mission Control -> Decline (or time-warp expire):** Offered `VesselRepairContract` (`Damaged Kerbin CSS-X Satellite VW2D-N`, `agent = RealChute`).
   - Save and exit KSP cleanly.
4. **Migrate Active Fleet `.craft` & Subassemblies (In VAB/SPH While Old Crafts Still Open):**
   - Swap `RC.stack` / `RC.radial` to new `OOPS_Parts` chutes and re-save:
     - `VAB/Athena 3.craft` + `Subassemblies/Athena 3.craft`
     - `VAB/Titan 2.craft` + `Subassemblies/Titan 2.craft`
     - `VAB/Ares 3.craft` (swap `2× RC.radial`; `parachuteSingle` auto-reverts to stock `ModuleParachute` once RealChute is gone — re-save after uninstall too)
     - `SPH/Helios 2.craft` (install new `2×` radial drag chutes on the already-stripped `79`-part craft)
     - Optional: `VAB/Orion 3 FT-1.craft`, `VAB/Athena 3 FT-1.craft`, `SPH/Helios 2 M1.craft` (or leave as archived historical craft).
   - Optionally clear `SPH/Auto-Saved Ship.craft` and stale `.craft.original` backups if desired.
5. **Uninstall `RealChute` & Clean `GameData/`:**
   - In **CKAN**: uninstall **`RealChuteForStock`** and **`RealChute`** (`0` reverse dependencies).
   - **Manually delete the entire `GameData/RealChute/` directory** (removes untracked `RC_ReStockPatches.cfg.disabled`, `RC_StockPatches.cfg.disabled`, and `Plugins/PluginData/` so `:NEEDS[RealChute]` evaluates strictly `False`).
   - Delete `GameData/OOPS_Patches/OOPS_RealChutePresets.cfg` (and repo copy `mods/OOPS_Patches/GameData/OOPS_RealChutePresets.cfg`).
   - Update `mods/OOPS_Patches/GameData/OOPS_VABOrganizer.cfg` (and copy to `GameData/OOPS_Patches/`) to remove `RC_*` / `SDHI_ParaDock_1_ClampOTron` and include the new `OOPS_Parts` chutes.
   - Clean RealChute hooks from `mods/OOPS_Patches/part_badges/{OOPSModBadgesAddon.cs,ModRegistry.cs}`, rebuild `OOPS_PartBadges.dll`, and copy to `GameData/OOPS_Patches/Plugins/`.
   - Delete `GameData/ModuleManager.ConfigCache` and `GameData/ModuleManager.ConfigSHA` to force a clean MM rebuild.
6. **Post-Uninstall Verification Gate:**
   - Launch KSP and load `OOPS` career save.
   - Confirm **zero** missing-part vessel deletion popups on save load.
   - Verify `GameData/ModuleManager.ConfigCache` shows `0` parts with `RealChuteModule`/`ProceduralChute` and all `5` stock/ReStock chutes (`parachuteSingle`, `parachuteLarge`, `parachuteDrogue`, `parachuteRadial`, `radialDrogue`) restored to `category = Utility` with `ModuleParachute` + `ModuleDragModifier` + ReStock `DRAG_CUBE`.
   - Switch to **`Hestia 1`** in flight, right-click the `3× parachuteRadial` and `2× radialDrogue` on the docked `mk1-3pod` lifeboat, and verify healthy stock `ModuleParachute` PAWs (`STOWED`, pressure/altitude sliders present, zero exceptions in `KSP.log`). Return to Space Center so `persistent.sfs` saves the clean stock modules.
   - Re-open and re-save `VAB/Ares 3.craft` so its `parachuteSingle` flushes stale `RealChuteModule` blocks.
   - Grep `KSP.log` for `RealChute` / `ProceduralChute` / `Cannot find a PartModule` to verify clean boot.
7. **Repository Cleanup & Validation:**
   - Update `fsw/specs.py`, `fsw/fleet/helios2.py`, `fsw/reentry.py`, `fsw/phases.py`, `fsw/aircraft.py`, `fsw/craft.py`, `tools/inspect_craft.py`, `tools/parts.py`, `tools/export_mods.py`, `mc/server/smoke_test.py`, `tests/test_{fsw,phases,spaceplane,tools}.py`, `docs/reference/fleet.md`, active `docs/blueprints/*.json`, `MODS.md`, and `.agents/skills/ksp-reference/SKILL.md`.
   - Run `.venv/bin/python tools/export_mods.py`, `.venv/bin/python -m pytest`, `.venv/bin/python tools/lint.py` (`0/0`), and offline `tools/inspect_craft.py` on all migrated active fleet crafts.

---

## 6. OOPS Fleet Parachute Roles Required for New `OOPS_Parts` Family

Every RealChute role actually flown or blueprinted by OOPS maps cleanly to a focused, pure-stock-`ModuleParachute` **single-chute** family (complementing the 5 restored ReStock stock chutes):

| Role | Mount & Form Factor | Active / Planned Craft | Mass & Body Target | Key Stock `ModuleParachute` & Hardware Requirements |
|---|---|---|---|---|
| **1. Radial Drag Chute** *(Runway Braking)* | Radial housing (aero tail-cone / dorsal pod) | `Helios 2` (`2×`), future heavy spaceplanes & jets | `87–115 t` Mk4 orbiter rollout (`65–92 m/s` -> `5 m/s`), Kerbin sea level | `autoCutSpeed = 5.0–8.0`, high-strength Kevlar-style canopy, `drag` in `name` & `title` (matches `fsw/aircraft.py`). **Engineering verify required:** confirm whether stock `ModuleParachute` permits deployment while `vessel.Landed == true` on runway rollout, or if `OOPS_Parts.dll` needs a tiny ground-deploy helper! |
| **2. Radial Drogue** *(High-Speed / Booster / Duna)* | Radial housing (medium / heavy) | `Titan 2` S2 (`4×`), `Odysseus 1` (`2×`), `Persephone 1` / `Ares 5` Duna lander (`2×`) | `5–28 t` Kerbin booster/interplanetary entry & `11.5 t` Duna entry | High thermal tolerance (`chuteMaxTemp = 1600`, `machHeatMultBase = 0.25`), **`clampMinAirPressure = 0.005`** (allows Duna high-altitude opening!), default `deployAltitude = 2500–4500 m`. |
| **3. Radial Main** *(Medium & Heavy Lift)* | Radial housing (Standard + Heavy-Lift variant or two sizes) | `Titan 2` S2 (`4×` heavy for `23–28 t` -> `5.4 m/s`), `Ares 3` / `Ares 5` / `Persephone 1` (`2–4×` Duna `5–11.5 t`), `Odysseus 1` (`4×` for `7.7–9.5 t` -> `6.5 m/s`) | Kerbin `5–28 t` splashdown (`5.5–6.5 m/s`) & Duna `0.067 atm` descent (`12–24 m/s` pre-flare) | **`clampMinAirPressure = 0.01`** (CRITICAL: stock `Mk2-R` clamps at `0.04 atm`, which fails to open in Duna Highlands!), heavy-lift `fullyDeployedDrag` + `ModuleDragModifier` scaled so `4×` land `Titan 2` S2 (`~25 t`) cleanly without 16-chute part spam. |
| **4. Inline Stack Main (`1.25 m` & `0.625 m`)** | Low-profile inline stack collar (top & bottom nodes, under docking port) | `Athena 3` CM (`1× 1.25 m`, `5.88 t` -> `6 m/s`), `Athena 4` / `Odysseus 1` (`1.25 m`), `M1 Payload 2` (`1.53 t`), probe return capsules (`0.625 m`, `0.6–1.5 t`) | Kerbin `0.6–6.5 t` capsule splashdown (`~6 m/s`) under nose docking port | Top + bottom stack nodes (`attachRules = 1,0,1,1,0`), **`ModuleFreeIva` pass-through** on `1.25 m` (`passThroughNodeA = bottom`, `passThroughNodeB = top`) so crew traverse from `Athena 3` `command-25-1` to `dockingPort2` / `B.A.S.`, hinged hatch doors + LED status light. |
| **5. Inline Stack Drogue (`1.25 m`)** *(Optional / High-Energy Pair)* | Low-profile inline stack collar (or pair `1.25 m` Inline Main + `2×` Radial Drogues) | High-energy lunar/Duna capsules (`Athena 3/4`, `Odysseus 1`) | `3.2–3.5 km/s` interplanetary / lunar Kerbin return | Because single-chute parts replace `RC_stack` Combo, capsules needing drogue stabilization pair `1.25 m` Inline Main with either a stacked `1.25 m` Inline Drogue OR `2×` Radial Drogues (also eliminates `RC_stack`'s dual-canopy `30 km` pre-arm burn-off trap). |
