# OOPS Session Handoff

## Career State
- **Save rules:** Hardcore — `No Reverts`, `enableGroundStations = False` (**KSC L3 `250G` DSN** + `Iris-Deep` `3× 169.4G` ring + `Iris-Duna` `3× 100G` ring + local Iris relays), `requireSignalForControl = True`, `plasmaBlackout = True`.
  - **IL-Verified `Snacks v1.29.0` (`SnacksUtils.dll`):** `snacksPerMeal = 1`, `mealsPerDay = 3`, `recyclerEfficiency2 = 40` (`1.80` net Snacks/Kerbal-day; `ScienceSkill` scales Soil/day throughput only, never above `40%`). Unloaded `SnacksBackgroundConverter` has 3 bugs (`OnSave` zeroes `solarFlux`, EC multiplied by `inputEfficiency`, blind to NFE `MX-1 'Garnet'` reactor) — fixed cleanly via **`Consume E.C. in background` (`backroundECUsage`) = `False`** in Difficulty Settings -> Snacks (keeps loaded `3 EC/s` intact). **EVA post-warp rule:** `onCrewOnEva` grants only `1.0` Snack (`2 h`) and `runProcessingBatch` catches up ~10 real s/day across all vessels -> never warp on EVA, and bounce to Space Center/Tracking Station (or quickload) before EVA after any `> 5`-day warp.
- **Engine & Mod State (`2026-12-20`):** **KSP Retooled `1.13.0.11134` (Unity 6.7)** with `-popupwindow -force-d3d12`, **FSR 4.1.2 Balanced** (`RX 9070 XT`), Scatterer TAA/SMAA disabled (`68` CKAN mods in `MODS.md`).
  - **Local `GameData/OOPS_Patches/`:** `ScienceJr_Dark.cfg` + `Snacks_ReStock.cfg` (endcaps verified clean in-game).
  - Pre-Retooled backup: `/home/schau/ksp_backups/oops_pre_retooled_2026-12-16.tar.gz`.
- **Live Career Telemetry (`Y25 D010 04:35`):** **`$3,705,176` funds** | **`4,199.1` sci banked** (`75/145` nodes — unlocked `improvedNuclearPropulsion`, `advNuclearPropulsion`, `nuclearPower`, `largeNuclearPower`, `scienceTech`; currently in R&D!) | **`827.2` rep** | All `8` available crew healthy (`Jeb`, `Bill`, `Bob`, `Val`, `Sivey`, `Podrod`, `Doodry`, `Rodbree`); `4` on `Hestia 1` (`Leested`, `Jouki`, `Lagergee`, `Munbro`).
  - **`Hestia 1` (`150.9 × 144.9 km`, `0.09°`):** **`993.0` Lab Data (`~4,965` sci queued!)** + `48.3` stored + overflow `Orion 3` duplicates stored inside station pods for future refills.
  - **Minmus 100% Closed Out:** `9/9` across EVERY surface & orbital science experiment (`5,148.1 / 5,397.0` sci earned; `Ionographer PD-22` RTG kit deployed on `Greater Flats`, streaming `+220.4` passive sci remaining; `Grand Slam` seismometer at `172/196` after `Orion 3` S2 impact scored `+57.1` sci).
- **Active Contracts (`3` — both Minmus contracts closed on `Orion 3`!):**
  - **KARA `Explore Duna (Probe)`:** remaining **`Return Home`** (`+$1,218,750`, `+38` sci — requires `VesselIsType = Probe` + `HasCrewCapacity = 0`, zero `RELAY` antennas).
  - **`Land on Duna` (`0/1`):** `+$150,000` comp, `+12` sci, `+31` rep (deadline None).
  - **`Land a rover on Duna` (`0/1`):** deadline None.
- **In Orbit / Deep Space:**
  - **LKO (`110.3 × 110.1 km`, `0.09°`) — `3.75 m` Propellant & Supply Depot (`~142 t`):** `6,480` LF / `7,920` Ox, `13,500` LCH4 / `4,500` Ox, `108,000` LH2 (cooling ON), `1,650` MP, `4,500` Snacks, `15,000` EC.
  - **`Hestia 1` (`150.9 × 144.9 km`):** `993.0` Lab Data (`~4,965` sci queued), `4` crew.
  - **Ike (`Argus Duna` `320 km` polar, `502 m/s`), Duna (`Iris Duna 1/2/3` `5,000 km` `100G` ring), Kerbin (`Iris Deep 1/2/3` `169.4G` ring, `Argus 4`), Mun (`Sisyphus 1` + `Ast. MPJ-627`, `Iris-Mun`, `Artemis 2/3` BG stations), Minmus (`Iris-Minmus`, `Argus-Minmus`, `Vigilance 1`, `Orion 1/2/3` BG stations & `Orion 3` empty `Phoebe 3` Ascent relic in `45 km` polar orbit).**
- **Completed & Archived (`missions/archive/`):** `Castor 0–8`, `Pollux 1`, `Hestia 1`, `Hestia Crew 1`, `Hestia Exp 1–5`, `Hestia Refit 1`, `Hestia Depot 1`, `Pollux Tug Depot`, `Artemis 1–3`, `Hestia Hab 1`, `Hestia Supply 1`, `Athena FT-1/2`, `Hermes 2–4`, `Iris-Mun`, `Selene 6`, `Argus 4`, `Cadmus-Minmus`, `Vigilance 1`, `Ares 1–2`, `Daedalus 1–2`, `Orion 1–2`, **`Orion 3`** (`orion_3.py`, `orion_3_phoebe.py`, `orion_3_s2_disposal.py`), `Helios FT-1`, `Iris-Deep`, `Sisyphus 1`, `Argus Duna Ike`, `Phoebe 3 FT-1/2`, `Titan 1 FT-1`.

---

## What Was Built, Flown & Decided This Session (`2026-12-19`–`20`)

### 1. `Orion 3` — 7-Biome Polar Minmus Grand Tour & Circumnavigation (`missions/archive/orion_3*.py`)
- **Result:** Closed out **100% of Minmus** (`9/9` across every crewed & instrument biome), flew **`346.0 km`** (`91.8%` of Minmus's circumference across 7 ballistic ZEM/ZEV hops: `Greater Flats -> Great Flats -> Slopes -> Lesser Flats -> Highlands -> Midlands -> Poles -> Greater Flats`), recovered **`124/124`** matched dual-copy experiments (`62` direct -> **`+2,035.7` sci** + `62` EVA-delivered by Bob to `Hestia 1` -> **`993.0` Lab Data / `~4,965` sci**), deployed RTG **`Ionographer PD-22`**, impacted `Kronos 1 S2` (`+57.1` sci), and completed **`Plant flag on Minmus.`** + **`First Crewed Landing on Minmus`** (`+$213.9k` net profit).
- **New `Athena 3` (`docs/blueprints/athena_3.json`, `20.12 t` pad, `CE-60 'Pavonis'` `468 s` ZBO `LH2/O`):** `3.65 t` lighter than `Athena 2` with **`+570 m/s` MORE Δv** (`3,130 m/s` post-LES 4-crew solo!).
- **Minmus Planetary Atlas generated:** `docs/maps/minmus_atlas.html`, `docs/maps/minmus_survey.json`, `docs/maps/minmus_layered_atlas.png`.

### 2. Interplanetary Naming Canon & Craft Studio 3D Blueprints Locked
- **Program / Vehicle Names (locked in `ksp-reference`):**
  - **`Odysseus 1`** — Nuclear Interplanetary Mothership class ([docs/blueprints/odysseus_1.json](file:///home/schau/code/ksp/docs/blueprints/odysseus_1.json), `76/76` `.mu` meshes, `0` overlaps): DRA 5.0 "Copernicus" × *Hermes* hybrid (`5.0 m` `H500-288 + H500-144 + EP-50` core, `4×` radial `S-4500 + SKLE-2-3 + H250-64` nacelles, `3× NV-100 'Neptune'` `201 kN / 950 s`, `MX-1 'Garnet'` `200 EC/s` + `6× XR-175` twin aft wings, `PPF-C 'Coriolis'` `8`-crew recycler, `PPD-8` + `Oculus`/`SCAN-R2`/`M4435` orbital science ring, `Communotron 88-88` + `16-S`, `PPD-MULT` `4`-port lander hub, `Mk4-1 'Amalthea'` `7`-crew + `Heat Shield (3.75m)` flush `3,800 m/s` return capsule). **`108.59 t` wet** (`41.4 t` under `Titan 1` `150 t` rating), **`34.97 m` tall** (`77.3 m` on `Titan 1`), **`516k` LH2**, **`3,616–3,824 m/s`** Δv (enough to even propulsively recapture `Odysseus 1` at Kerbin for reuse!).
  - **`Persephone 1`** — Single-Stage Reusable Planetary Excursion Lander ([docs/blueprints/persephone_1.json](file:///home/schau/code/ksp/docs/blueprints/persephone_1.json), `37/37` `.mu` meshes, `0` overlaps): `3`-seat (`Mk2 + Mk1 Lander Can`), `2× Terrier` (`120 kN`, `345 s`), `13.70 t` uncrewed / `14.35 t` 3-crew + repackable `4× RC_radial` chutes -> **`2,263 m/s` Vac**, **`2.74` Duna SL TWR**, **`7.72` Ike Vac TWR**, `7.92 m` wide `0.68:1` stance (`49.2°` tip angle), needs `2.69–6.41 t` LFO top-up on `Odysseus 1` between Duna and Ike.
  - **`Odyssey`** — Crewed Interplanetary Expedition program (`Odyssey 1`, ...).
- **Verified `SystemHeat` / `KerbalAtomics` ground truth:** `SystemHeatFissionEngines` is NOT installed -> `Neptune`/`Poseidon` impose **`0 kW`** on `SystemHeat`; only `MX-1 'Garnet'` (`700 kW @ 750 K`) needs `6× XR-175` (`787.5 kW`, `0.60 t`).
- **Housekeeping completed:** `Snacks_ReStock.cfg` endcaps verified clean; `Titan 1 Booster` SRBs rotated `90°` North/South and saved; `scratch/` added to `.gitignore`.

---

## Next Session Plan (Ordered Priority)

### Priority #1 (MANDATORY BEFORE NEXT MISSION) — Hard Post-`Orion 3` Process, FSW & Stage 6 Debrief Audit
Operator explicitly requested fixing these systemic leaks at the root before flying another mission:
1. **Formalize Stage 6 (`Post-Flight Debrief, Root-Cause Fix & Clean-Tree Commit Gate`)** in `AGENTS.md` and `.agents/skills/oops-delegation/SKILL.md` so no mission closes until (a) run-log anomalies & calibrated constants are recorded, (b) confirmed `fsw/`/`tools/`/`ksp-reference`/VAB fixes are applied or explicitly ticketed, and (c) `git status` is clean and committed.
2. **`fsw/maneuver.py` — Pre-burn thrust-vs-control alignment guard:** In `execute_next_node()`, compare `vessel.parts.controlling` forward vector vs active engines' thrust direction; if `dot < 0` (`180°` flipped post-dock root, like `Orion 3`'s `EP-25` incident), disarm and abort at `0.0 m/s` burned.
3. **`fsw/craft.py` + `tools/lint.py` — Explicit control-point primitive:** Promote `craft.set_control_from(part_name)` and make `set_control_from_root()` warn/reject if `root` is a non-command part (`EnginePlate*`, `fairing*`, `dockingPort*`), preventing docked-root flips across all future missions.
4. **`AGENTS.md` Rule 10 & `oops-delegation` — Remove abrasive UT wait-caps on routine apsis burns:** Clarify UT wait guards belong ONLY on interplanetary/solar/target-vessel transfers, NEVER on routine same-SOI `change_apoapsis` / `change_inclination` / `circularize` apsis burns (eliminates the `Orion 3` `48 h` vs `61 h` Minmus-return false abort). Also codify `collect_science=False` on multi-`ScienceBox` crewed reentries and empirical `sm_sep_bias_deg` (`Athena 3`: `1.0°`, `Athena 2`: `22.0°`).
5. **`tools/inspect_craft.py` — Two new VAB checks:** Warn if a saved craft's `ROOT` is non-command (skipping `--payload` booster subassemblies), and flag any `dockingPort*` with `crossfeed = True` on fueled craft.
6. **VAB subassembly fixes (quick operator pass):**
   - Bump **`Athena 3`** MP from `100 -> 160–180 MP` (3 dockings ran `100 MP` dry before `Hestia 1`!).
   - Add `4×` RCS blocks + `OKTO2` to **`Phoebe 3`** subassembly if it ever flies again.

### Priority #2 — R&D Shopping (`4,199.1` sci banked + `~4,965` sci cooking in `Hestia 1`)
- Ready to buy right now in R&D (`4,199.1` sci):
  - **`Specialized Fuel Storage` (`1,000`):** `H500-288`, `H500-144`, `H375-144`, `EP-50` (for `Odysseus 1`).
  - **`Specialized Landers` (`1,000`) -> `Heavy Landers` (`1,500`) = `2,500`:** **`Mk4-1 'Amalthea'`** (`7`-crew return pod for `Odysseus 1`).
  - **`Advanced Motors` (`550`):** `TR-2L` ruggedized wheels for **`Ares 4`** Duna Rover.
  - Total = `4,050` sci (leaves `149.1` sci + `~4,965` sci cooking in `Hestia 1` for `3.75 m` station parts / `Mk4` SSTO tree!).

### Priority #3 — Duna Proving Campaign (Zero Unproven Parts on `Odyssey 1`)
*(Check next Duna transfer window from `Y25 D010` at start of next session!)*
1. **`Ares 3` (Uncrewed Duna Sample Return):** Closes KARA `Explore Duna (Probe)` (`+$1.22M`, `+38` sci) + `Land on Duna` (`+$150k`) while proving Duna entry, RealChute/retro landing, Duna ascent, Duna->Kerbin return, and `3,800 m/s` Kerbin reentry uncrewed.
2. **`Ares 4` (Uncrewed Duna Rover w/ `SPRT Medium Scanning Arm`):** Closes `Land a rover on Duna` and scouts boulder-free crewed landing zones + surface features.
3. **`Odyssey FT-1` (Uncrewed Nuclear / Cryo / `Amalthea` `3,800 m/s` Reentry Flight Test on `Titan 1`):** Proves `3× Neptune` + `MX-1 'Garnet'` + `6× XR-175` + `CryoTanks` LH2 cooling + `Mk4-1 'Amalthea'` + `Heat Shield (3.75m)` at `3,800 m/s` Kerbin reentry before committing 7 Kerbals to **`Odyssey 1`** (`Odysseus 1` + `Persephone 1`).
