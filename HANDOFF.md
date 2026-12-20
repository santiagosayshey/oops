# OOPS Session Handoff

## Career State
- **Save rules:** Hardcore — `No Reverts`, `enableGroundStations = False` (**KSC L3 `250G` DSN** + `Iris-Deep` `3× 169.4G` ring + `Iris-Duna` `3× 100G` ring + local Iris relays), `requireSignalForControl = True`, `plasmaBlackout = True`.
  - **IL-Verified `Snacks v1.29.0` (`SnacksUtils.dll`):** `snacksPerMeal = 1`, `mealsPerDay = 3`, `recyclerEfficiency2 = 40` (`1.80` net Snacks/Kerbal-day). `Consume E.C. in background` (`backroundECUsage`) = `False` fixes all 3 unloaded converter bugs. **EVA post-warp rule:** never warp on EVA, and bounce to Space Center/Tracking Station before EVA after any `> 5`-day warp.
- **Engine & Mod State (`2026-12-20`):** **KSP Retooled `1.13.0.11134` (Unity 6.7)** with `-popupwindow -force-d3d12`, **FSR 4.1.2 Balanced** (`RX 9070 XT`), Scatterer TAA/SMAA disabled (`MODS.md` synced via `tools/export_mods.py` after safely uninstalling `FelineUtilityRovers`, `SDHI-ServiceModuleSystem`, `SpaceXLegs`, and `KerbalPlanetaryBaseSystems` — all `0` hits in save/crafts — and marking `CommunityCategoryKit` user-selected).
  - **Local `GameData/OOPS_Patches/`:** `ScienceJr_Dark.cfg`, `Snacks_ReStock.cfg`, `CubicStrut_Insulated.cfg`, `MPE_MinmusBoulderFix.cfg`, **`OOPS_VABOrganizer.cfg`** (`20` tabs, `0` `Misc`, `0%` dup, `0` empty tabs, `Science -> SCANsat Scanners`, `FuelTank -> engineMount`, `Cargo` populated with `EVA & KAS`, `4` exclusive CCK suites with stock `SimpleIcons`), and **`Plugins/OOPS_PartBadges.dll`** (footer-only `[Mod: ...]` RMB tags incl. `OOPS_Parts -> OOPS Aerospace` + `RealChute` runtime `Utility` dedupe).
  - **Custom Part Mod `GameData/OOPS_Parts/`:** **`ALR-25 'InSight'`** (`2.5 m` articulated rigid landing ring) + **`Plugins/OOPS_Parts.dll`** (`ModuleOOPSArticulatedLeg`).
  - Pre-Retooled backup: `/home/schau/ksp_backups/oops_pre_retooled_2026-12-16.tar.gz`.
- **Live Career Telemetry (`Y27 D119 00:12`):** **`$3,705,176` funds** | **`219.3` sci banked** (**`86/145` nodes** — unlocked `specializedLanders`, `heavyLanders`, `expAircraftEngines`, `aerospaceComposites`, `specializedCommandCenters`, `metaMaterials`, `orbitalAssembly`, `logistics`, `advLogistics`, `expNuclearPropulsion`, `advancedMotors`; skipped `specializedFuelStorage`) | **`827.2` rep** | `8` available crew; `4` on `Hestia 1`.
  - **`Hestia 1` (`150.9 × 144.9 km`, `0.09°`):** `4` crew, `901.4/6400` Snacks (`~125 d` active buffer — check before `838 d` Duna warp!), **`951.3` Lab Data (`~4,757` sci still queued to cook passively during Duna flights)**.
  - **`Hestia 2 Resupply Station` (`110.3 × 110.0 km`, `0.09°`):** `100%` full (`6,480` LF, `12,420` Ox, `13,500` LCH4, `108,000` LH2, `1,650` MP, `4,500` Snacks, `15,000` EC).
- **Active Contracts (`3`):**
  - **KARA `Explore Duna (Probe)`:** remaining **`Return Home`** (`+$1,218,750`, `+38` sci — `VesselParameterGroup` requires `STRONG` `Landed on Duna` vessel lineage, `VesselIsType = Probe`, `HasCrewCapacity = 0`, zero `RELAY` antennas).
  - **`Land on Duna` (`0/1`):** `+$150,000` comp, `+12` sci, `+31` rep.
  - **`Land a rover on Duna` (`0/1`):** deadline None.
- **Completed & Archived (`missions/archive/`):** `Castor 0–8`, `Pollux 1`, `Hestia 1`, `Hestia Crew 1`, `Hestia Exp 1–5`, `Hestia Refit 1`, `Hestia Depot 1`, `Pollux Tug Depot`, `Artemis 1–3`, `Hestia Hab 1`, `Hestia Supply 1`, `Athena FT-1/2`, `Hermes 2–4`, `Iris-Mun`, `Selene 6`, `Argus 4`, `Cadmus-Minmus`, `Vigilance 1`, `Ares 1–2`, `Daedalus 1–2`, `Orion 1–3`, `Helios FT-1`, `Iris-Deep`, `Sisyphus 1`, `Argus Duna Ike`, `Phoebe 3 FT-1/2`, `Titan 1 FT-1`.

---

## What Was Built & Verified This Session (`2026-12-20`)

### 1. R&D Unlocks (`75 -> 86/145` Nodes) & Mod/VAB Overhaul
- Unlocked `Mk4-1 'Amalthea'`, `BROADSWORD` & `CUTLASS`, `CRG-120` / `Mk4` composites, full `3.75 m` station/centrifuge kit (`PXL-2 'Fate'`, `PXL-E 'Mercury'`, `Grande`/`Mondo` ports), `Experimental Nuclear Propulsion`, and `Advanced Motors`.
- Pruned 4 unused dated mods (`FelineUtilityRovers`, `SDHI`, `SpaceXLegs`, `KPBS` — `-175` parts, `0` save/craft hits).
- Built & verified `OOPS_VABOrganizer.cfg` (`20` tabs, `0` `Misc`, `0%` dup, `0` empty tabs, stock `SimpleIcons`) + footer-only `OOPS_PartBadges.dll` (`tools/oops_part_badges/`) + `tools/parts.py` schema v5 (`cck-*` & `RealChute` cataloged).

### 2. Custom KSP Part Mod Pipeline & `ALR-25 'InSight'` Flight-Qualified (Phases 0–3.6 Complete)
- **Toolchain installed:** Blender `4.2.9 LTS` (`/home/schau/.local/bin/blender` -> `~/.local/opt/blender-4.2.9-linux-x64/blender`) + Taniwha's `io_object_mu` (`/home/schau/.config/blender/4.2/scripts/addons/io_object_mu`).
- **Reusable skill created:** [`.agents/skills/ksp-part-modding/SKILL.md`](file:///home/schau/code/ksp/.agents/skills/ksp-part-modding/SKILL.md) — documents the full 5-phase pipeline, Cycles PBR -> KSP `Deferred` texture bake, `Load(Model)` texture-colocation rule, `B9PartSwitch`, and Tier 1/2 kRPC `0.8.0` control.
- **Spec & concept art:** [docs/reports/oops_lander_legs_spec.md](file:///home/schau/code/ksp/docs/reports/oops_lander_legs_spec.md) + `docs/concepts/*.jpg|png|gif`.
- **Live verified `ALR-25 'InSight'` (`2.5 m`, `advLanding`):**
  - Source: `tools/oops_parts_blender/` (`kinematics.py`, `alr_builder.py`, `materials_pbr.py`, `export_alr_mu.py`, `test_kinematics.py`) + `tools/oops_parts_plugin/` (`ModuleOOPSArticulatedLeg.cs` -> `OOPS_Parts.dll` `15 KB` `net472`).
  - Features verified in-game (VAB + Pad): `3/4/6`-leg count, `Slim Flange` vs flush `Compact Rimless` (`z_brace = +55 mm`, `z_hinge = +340 mm`), 4 selectable footpads (`#1 Ribbed Saucer`, `#3 Octagonal Molded EPDM Dust-Boot`, `#4 Tri-Lobe Rocker`, `#6 Chamfered Square Heavy Twin-Web`), metallic `Flight Metal` vs glossy black-chrome/DLC `Dark Thermal`, live VAB/Flight/kRPC **`Target Splay` (`30°–60°`)** + independent **`Leg Length` (`0.70x–1.35x`, `maxStrokeMeters = 0.75`)** on zero-bounce rigid colliders. Cataloged cleanly in `tools/parts.py`.

### 3. `Ares 3` (Duna Sample Return + Nuclear/Cryo Proving) — Stages 1 & 2 Complete
- **Stage 1 Recon & Stage 2 Craft Studio Blueprint:** [docs/blueprints/ares_3.json](file:///home/schau/code/ksp/docs/blueprints/ares_3.json) (`74` parts, `62/62` `.mu` meshes, `27.86 t` on `Kronos 1`, `0` crew, zero `RELAY` antennas).
  - **Engine thermal catch:** `NV-GE 'Liberator'` has uncooled stock heat (`1,310`, no `ModuleActiveRadiator`, `SystemHeat` replaces external radiators) -> uses **`2× NV-100 'Neptune'`** on `EP-37` + `MX-1 'Garnet'` + `6× XR-175` + `2× H375-72 + H375-36` (`135k` LH2, `4,607 m/s` RT -> captures back into `125 km` LKO as a reusable nuclear tug).
  - **DOR profile:** Return Capsule (`RC-001S` root + `ScienceBox` + `HS 1.25m` + `RC_stack`) rides down on Lander (`Duna P4`: `+6.60°, +89.70°`, `560 m`), preserving `Explore Duna (Probe)` `STRONG` lineage; Ascent Stage stays docked on return to execute KSC deorbit from `125 km` LKO.
  - **Next Duna window from `Y27 D119`:** **`Y29 D105` (`+838 d` out)** -> arrival `Y29 D397`, return `Y31 D074` -> `Y31 D390`.

---

## Next Session Plan (Ordered Priority)

1. **Phase 4 — Complete 5-Size `ALR` Family (`0.625 m` – `3.75 m`, load `ksp-part-modding` skill):**
   - Generate the remaining 4 distinct structural tiers from `tools/oops_parts_blender/` (capped at `3.75 m`, NOT lazy scaled clones — each matches `spec_03_seven_size_family.jpg` and shares `OOPS_Parts.dll` + all `B9PartSwitch` switchers):
     - **`ALR-06 'Surveyor'` (`0.625 m`, `landing`):** Slim precision rim, bare slender single-tube legs, fine V-bracing rods.
     - **`ALR-12 'Viking'` (`1.25 m`, `landing`):** CNC-ribbed slim flange, sleek single tube w/ Kapton band & paired A-frame.
     - **`ALR-18 'Phoenix'` (`1.875 m`, `advLanding`):** Bolted collar, compact corrugated bellows sleeve + paired A-frame.
     - **`ALR-37 'Intrepid'` (`3.75 m`, `heavyLanding`):** Double-flanged isogrid rim, **twin-tube parallel legs**, reinforced A-frame & oversized clevises.
2. **Finish `Ares 3` (Stages 3–6) & Duna Proving Campaign:**
   - Operator builds `Ares 3` on `Kronos 1` from [ares_3.json](file:///home/schau/code/ksp/docs/blueprints/ares_3.json) in VAB (optionally swapping `4× LT-2` for `ALR-25 'InSight'`!) -> run `tools/inspect_craft.py`, author `missions/ares_3_carrier.py` + `missions/ares_3_lander.py`, run Stage 4 Pre-Flight Auditor, and launch!
   - **`Ares 4` (Perseverance + Ingenuity):** `Planetside MMSEV` / `RoveMate` Duna Rover (`OP-E` arm, `Surface Scanning Module`, `KAS` `RTS-1` hose, `EAS-1` seats) carrying a **`~0.5 t` Breaking Ground coaxial electric Duna Helicopter** scout drone -> targets `Duna H1` (`Midland Sea`, `388 m`).
   - **`Amalthea FT-1` & `Helios 2` (Mk4 Cargo SSTO):** Good fits during the `+838 d` gap before `Y29 D105` Duna departure (plus check `Hestia 1` `901` Snacks / `951` lab data before warping `+838 d`).
   - **Redesign `Odysseus 1` as pure `3.75 m` stack** (`Amalthea` + `PXL-2 'Fate'` + `PXL-E 'Mercury'` + `H375-72` + verified thermal NTRs — no `5.0 m` tanks needed) before `Odyssey 1`.
3. **Optional minor cleanup:** `mc/server/smoke_test.py:516` (`Artemis 3 Stage 9 dV` bound drift from `modMass` fix).
