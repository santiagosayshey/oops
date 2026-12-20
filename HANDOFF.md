# OOPS Session Handoff

## Career State
- **Save rules:** Hardcore — `No Reverts`, `enableGroundStations = False` (**KSC L3 `250G` DSN** + `Iris-Deep` `3× 169.4G` ring + `Iris-Duna` `3× 100G` ring + local Iris relays), `requireSignalForControl = True`, `plasmaBlackout = True`.
  - **IL-Verified `Snacks v1.29.0` (`SnacksUtils.dll`):** `snacksPerMeal = 1`, `mealsPerDay = 3`, `recyclerEfficiency2 = 40` (`1.80` net Snacks/Kerbal-day). `Consume E.C. in background` (`backroundECUsage`) = `False` fixes all 3 unloaded converter bugs. **EVA post-warp rule:** never warp on EVA, and bounce to Space Center/Tracking Station before EVA after any `> 5`-day warp.
- **Engine & Mod State (`2026-12-20`):** **KSP Retooled `1.13.0.11134` (Unity 6.7)** with `-popupwindow -force-d3d12`, **FSR 4.1.2 Balanced** (`RX 9070 XT`), Scatterer TAA/SMAA disabled.
  - **Local `GameData/OOPS_Patches/`:** `ScienceJr_Dark.cfg`, `Snacks_ReStock.cfg`, `CubicStrut_Insulated.cfg`, `MPE_MinmusBoulderFix.cfg`, **`OOPS_VABOrganizer.cfg`** (`20` tabs, `0` `Misc`, `0%` dup, `0` empty tabs; merged `MunksFixes` `lfoSpaceplane` into `lf` relabeled **`Jet & Spaceplane Fuel`**), **`OOPS_RealChutePresets.cfg`** (`OOPS Duna Lander Combo 1.25m` updated to post-`Ares 1` safe altitudes: Kevlar drogue `12 -> 6 km` cut `1.2 km`, Nylon `50 m` main `5 -> 1.5 km`), and **`Plugins/OOPS_PartBadges.dll`** (`OOPS_Parts -> OOPS Aerospace` + `RealChute` runtime `Utility` dedupe).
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

### 1. `Ares 3` & `Ares 3 Lander` VAB Stack Complete & Verified (`0` Blockers)
- **`Ares 3 Lander` (`26` parts, `5.04 t` wet / `4.64 t` post-Duna-HS):** `Probodobodyne CYL` root (`0` crew, `0` relays), `FL-TX440` + `LV-909 "Terrier"` (**`2,172 m/s` Vac**, `4.17` Duna TWR), `ALR-18 'Phoenix'`, `2× OKEB-4R` solar, `4× RV-1X` + `32` MP + `16-S` tucked inside `1.875 m` wake, `200` Kerbin / `100` Duna Ablator, `dockingPort2` crossfeed disabled.
- **Dual `RC.stack` RealChutes hardened against `Ares 1` supersonic burn-up** (written directly into `VAB/Ares 3 Lander.craft` & `VAB/Ares 3.craft`, synced to `OOPS_RealChutePresets.cfg`):
  - **Stage 4 (`Duna Combo Chute`):** Kevlar `12 m` drogue `12 km -> 6 km` (cut `1.2 km`), Nylon `50 m` main `5 km -> 1.5 km`.
  - **Stage 0 (`Kerbin Combo Chute`):** Kevlar `3.5 m` drogue `8 km -> 2.5 km` (cut `650 m`), Nylon `32 m` main `1.2 km -> 800 m`.
- **Full `Ares 3` launch stack (`91` parts, `130.9 t` on `Atlas 2`):** `S1 TWR 1.38`, `S2 TWR 1.48`, **`4,093 m/s` Vac** to LKO; inverted lander nose-docked onto `2.5 m` Nuclear Tug (`1× NV-100 'Neptune'`, `2× H250-64` pure `LH2` `96k u`, `2× MN-2 'Kerbopower'` + `4× VF-60`, `2× 88-88` direct, `17.6 t` stack, `0.39` LKO TWR, **`4,559 m/s` combined / `~5,140 m/s` effective round-trip**).
- **Pre-flight script notes for `Ares 3` Stage 3:** (a) set `Control From Here` on tug's upright `RC-L01` at launch since root `Probodobodyne CYL` is inverted; (b) on Duna, stage ONLY Stage 4 at `<= 450 m/s` (never unfiltered `arm_parachutes()`); (c) patch `fsw/reentry.py` to skip already-`cut` parachutes so the spent Duna `RC.stack` above `TD-18` doesn't stall `reenter_and_land()` on Kerbin return.

### 2. Tooling & Rules Updates
- **`AGENTS.md`:** Added mandatory hard brevity & progressive-disclosure rules under `Communication & Session Hygiene`.
- **`tools/inspect_craft.py`:** Fixed `ModuleProceduralFairing` `stagingEnabled = False` reporting (`staging=off` / `stg=off`) and `ModuleDeployableSolarPanel` detection (`OKEB-4R`).

---

## Next Session Plan

1. **`Helios 2` SPH Build & Big `Hestia 1` Snacks Resupply:**
   - Build `Helios 2` in SPH from [docs/blueprints/helios_2.json](file:///home/schau/code/ksp/docs/blueprints/helios_2.json) (`71` parts, `36–40 t` cargo `CRG-240`, `2× BROADSWORD + 2× CUTLASS`) -> flight-test / fly a major Snacks resupply to **`Hestia 1`** (`891/6400` Snacks = `~124` days left vs `~490` days to `Y29 D105` Duna window).
2. **`Ares 3` Flight (Stages 3–5):**
   - Patch `fsw/reentry.py` (`cut`-chute skip) -> author `missions/ares_3_*.py` -> Stage 4 Pre-Flight Auditor -> launch for `Y29 D105` Duna window.
3. **Backlog:** `Ares 4` (Duna Rover + Breaking Ground coaxial drone), `Odysseus 1` `3.75 m` redesign.
