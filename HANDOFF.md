# OOPS Session Handoff

## Career State
- **Save rules:** Hardcore — `No Reverts`, `enableGroundStations = False` (**KSC L3 `250G` DSN** + `Iris-Deep` `3× 169.4G` ring + `Iris-Duna` `3× 100G` ring + local Iris relays), `requireSignalForControl = True`, `plasmaBlackout = True`.
  - **IL-Verified `Snacks v1.29.0` (`SnacksUtils.dll`):** `snacksPerMeal = 1`, `mealsPerDay = 3`, `recyclerEfficiency2 = 40` (`1.80` net Snacks/Kerbal-day). `Consume E.C. in background` (`backroundECUsage`) = `False` fixes all 3 unloaded converter bugs. **EVA post-warp rule:** never warp on EVA, and bounce to Space Center/Tracking Station before EVA after any `> 5`-day warp.
- **Engine & Mod State (`2026-12-20`):** **KSP Retooled `1.13.0.11134` (Unity 6.7)** with `-popupwindow -force-d3d12`, **FSR 4.1.2 Balanced** (`RX 9070 XT`), Scatterer TAA/SMAA disabled.
  - **Local `GameData/OOPS_Patches/`:** `ScienceJr_Dark.cfg`, `Snacks_ReStock.cfg`, `CubicStrut_Insulated.cfg`, `MPE_MinmusBoulderFix.cfg`, **`OOPS_VABOrganizer.cfg`** (`20` tabs, `0` `Misc`, `0%` dup, `0` empty tabs; merged `MunksFixes` `lfoSpaceplane` into `lf` relabeled **`Jet & Spaceplane Fuel`**), **`OOPS_RealChutePresets.cfg`** (single `OOPS Duna Lander Combo 1.25m` preset — imports on next KSP restart), and **`Plugins/OOPS_PartBadges.dll`** (`OOPS_Parts -> OOPS Aerospace` + `RealChute` runtime `Utility` dedupe).
  - **Custom Part Mod `GameData/OOPS_Parts/`:** Complete 5-size **`ALR` Articulated Landing Ring** family (`0.625 m`–`3.75 m`) + **`Plugins/OOPS_Parts.dll`** (`ModuleOOPSArticulatedLeg`).
  - Pre-Retooled backup: `/home/schau/ksp_backups/oops_pre_retooled_2026-12-16.tar.gz`.
- **Live Career Telemetry (`Y28 D041 02:36`):** **`$3,705,176` funds** | **`164.8` sci banked** (**`88/145` nodes** — full `MarkIVSystem` + `BROADSWORD` / `CUTLASS` / `SCIMITAR` / `J-N500 'Project Eeloo'` unlocked) | **`827.2` rep** | `8` available crew; `4` on `Hestia 1`.
  - **`Hestia 1` (`150.9 × 144.9 km`, `0.09°`):** `4` crew, **`552.8` Lab Data** still cooking. Check Snacks buffer before warping to `Y29 D105` Duna window.
  - **`Hestia 2 Resupply Station` (`110.3 × 110.0 km`, `0.09°`):** `100%` full (`6,480` LF, `12,420` Ox, `13,500` LCH4, `108,000` LH2, `1,650` MP, `4,500` Snacks, `15,000` EC).
- **Active Contracts (`3`):**
  - **KARA `Explore Duna (Probe)`:** remaining **`Return Home`** (`+$1,218,750`, `+38` sci — `VesselParameterGroup` requires `STRONG` `Landed on Duna` vessel lineage, `VesselIsType = Probe`, `HasCrewCapacity = 0`, zero `RELAY` antennas).
  - **`Land on Duna` (`0/1`):** `+$150,000` comp, `+12` sci, `+31` rep.
  - **`Land a rover on Duna` (`0/1`):** deadline None.
- **Completed & Archived (`missions/archive/`):** `Castor 0–8`, `Pollux 1`, `Hestia 1`, `Hestia Crew 1`, `Hestia Exp 1–5`, `Hestia Refit 1`, `Hestia Depot 1`, `Pollux Tug Depot`, `Artemis 1–3`, `Hestia Hab 1`, `Hestia Supply 1`, `Athena FT-1/2`, `Hermes 2–4`, `Iris-Mun`, `Selene 6`, `Argus 4`, `Cadmus-Minmus`, `Vigilance 1`, `Ares 1–2`, `Daedalus 1–2`, `Orion 1–3`, `Helios FT-1`, `Iris-Deep`, `Sisyphus 1`, `Argus Duna Ike`, `Phoebe 3 FT-1/2`, `Titan 1 FT-1`.

---

## What Was Built & Verified This Session (`2026-12-20`)

### 1. Phase 4 Complete — Full 5-Size `ALR` Family Deployed & Verified In-Game
- Renamed `ALR-25 'InSight'` -> **`ALR-25 'Insight'`** and rewrote descriptions + `B9PartSwitch` blurbs across all 5 tiers in dry KSP tone.
- Built distinct structural geometry per tier in [tools/oops_parts_blender/tiers/](file:///home/schau/code/ksp/tools/oops_parts_blender/tiers/) (`alr06.py`, `alr12.py`, `alr18.py`, `alr37.py` + `common.py`), Cycles macro sheets (`docs/concepts/blender_p4_alr{06,12,18,37}_macro.png`), and multi-tier UV-bake/`.mu`/`.cfg` exporter ([export_tier_mu.py](file:///home/schau/code/ksp/tools/oops_parts_blender/export_tier_mu.py)). Zero C# changes needed in `OOPS_Parts.dll`.
- All 5 tiers (`oops-alr-0625` `'Surveyor'`, `oops-alr-125` `'Viking'`, `oops-alr-1875` `'Phoenix'`, `oops-alr-250` `'Insight'`, `oops-alr-375` `'Intrepid'`) parsed `0` errors via `tools/mu_parser.py`, deployed to `GameData/OOPS_Parts/Parts/ALR/`, visually confirmed in VAB, and indexed in `tools/parts.py` + Craft Studio (`1,385` parts).
- Updated `OOPS_VABOrganizer.cfg` to merge `Spaceplane Fuel` (`lfoSpaceplane`) into `lf` (`Jet & Spaceplane Fuel`) and updated `MODS.md`.

### 2. `Helios 2` (`Mk4` Heavy Cargo SSTO) — Stage 1 Recon & Stage 2 Blueprint Complete
- **Blueprint:** [docs/blueprints/helios_2.json](file:///home/schau/code/ksp/docs/blueprints/helios_2.json) (`71` parts, `41/41` `.mu` meshes, `0` fallbacks, 100% `UNLOCKED`, Option A: `36–40 t` LKO cargo in `CRG-240`, `2× BROADSWORD + 2× CUTLASS`, `Big-S` wings, `2× LY-60` nose + `4× LY-99` main gear, `16.1°` tail-strike, `3.7 cm` loaded->empty CoM shift, `STABLE` across all 5 Kerbin Wind Tunnel regimes). Parked for later SPH build.

### 3. `Ares 3 Lander` (In-Progress VAB Design)
- Operator is designing a NASA Phoenix-inspired single-stage Duna lander (`Ares 3 Lander`, `19` parts, `4.598 t` wet / `4.00 t` without shield: `nfex-probe-cyl-1`, `2× OKEB-4R` retractable circular solar blankets, `FL-TX440`, `ALR-18 'Phoenix'`, `LV-909 "Terrier"` `2,703 m/s` Vac / `4.84` Duna TWR, `EP-18`, `HeatShield1p5` `300` Ablator, `RC.stack`, `dockingPort2`) to decouple from a nuclear tug, land on Duna, launch back to Duna orbit, and dock with the tug.
- Remaining VAB items on `Ares 3 Lander`: switch `2× RV-105` (`±X` only) to `4× RV-105` (4-way symmetry) + increase MP (`16 -> 32–60 MP`), disable `dockingPort2` fuel crossfeed, and apply `OOPS Duna Lander Combo 1.25m` preset (from `OOPS_RealChutePresets.cfg` after next KSP restart).

---

## Next Session Plan

1. **Finish `Ares 3` VAB Design & Flight (Stages 3–5):**
   - Finish `Ares 3 Lander` + nuclear tug (with return pod / LKO capture strategy) in VAB -> `tools/inspect_craft.py` -> author `missions/ares_3_*.py` -> Stage 4 Pre-Flight Auditor -> launch for `Y29 D105` Duna window (check `Hestia 1` Snacks before warping).
2. **Later:** `Helios 2` SPH build & flight test (`docs/blueprints/helios_2.json`), `Ares 4` (Duna Rover + Breaking Ground coaxial drone), `Odysseus 1` `3.75 m` redesign.
