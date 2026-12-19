# OOPS Session Handoff

## Career State
- **Save rules:** Hardcore — `No Reverts`, `enableGroundStations = False` (**KSC L3 `250G` DSN** + `Iris-Deep` `3× 169.4G` ring + `Iris-Duna` `3× 100G` ring + local Iris relays), `requireSignalForControl = True`, `plasmaBlackout = True`. (`Snacks` `loseFundsWhenHuntry = False` verified; `canStarveToDeath = False`.)
- **Engine & Mod State (`2026-12-18`):** **KSP Retooled `1.13.0.11134` (Unity 6.7)** with `-popupwindow -force-d3d12`, **FSR 4.1.2 Balanced** (`RX 9070 XT`), Scatterer TAA/SMAA disabled (`68` CKAN mods in `MODS.md`). Added local ReStock Dark variant for 1.25 m inline `SC-9001 Science Jr.` in `GameData/OOPS_Patches/ScienceJr_Dark.cfg` + `Textures/restock-materialbay-125-dark.png` (matching `FL-T200 Dark`, interior bay `Mat[1..5]` untouched). Pre-Retooled backup at `/home/schau/ksp_backups/oops_pre_retooled_2026-12-16.tar.gz`.
- **Live / Cached Career Telemetry (`Y22 D235 04:36`):** **`$3,774,075` funds** | **`1,580.2` sci** (`+1,140.9` direct from `Artemis 3` + `+38.8` Mun `Ionographer`/impact; `69/145` nodes — ready for R&D tech unlock spree) | **`815.0` rep** | `Hestia 1` (`4` crew, `100%` closed-loop Snacks, **`988.2` Lab Data** / `~4,940` sci queued to cook) | All `8` available crew healthy.
- **KSC Facilities:** **ALL Level 3** (VAB & SPH unlimited parts; `KSC Enhanced 2.0.0`).
- **Active contracts (`3`):**
  - **KARA `Explore Duna (Probe)`:** remaining **`Return Home`** (`+$1,218,750`, `+38` sci — requires `VesselIsType = Probe` + `HasCrewCapacity = 0`, zero `RELAY` antennas).
  - **`Land on Duna` (`0/1`):** `+$150,000` comp, `+12` sci, `+31` rep (deadline None).
  - **`Land a rover on Duna` (`0/1`):** deadline None.
- **In Orbit / Deep Space:**
  - **Ike — `Argus Duna`:** `320.2 × 319.8 km @ 87.00°` polar Ike, `~99.5%` SCANsat + `M700` complete, `502 m/s` remaining.
  - **Duna — `Iris Duna 1 / 2 / 3`:** `3×` single-`RA-100` (`100G`) equilateral ring at `5,000.1 × 5,000.0 km` (`762 m/s` LFO + `7.1 MP` spare each; `158,114 km` range to `16-S`).
  - **Mun — `Sisyphus 1` + `Ast. MPJ-627`:** `58.0 × 57.5 km` (`0.06°`), `38.55 t`, `292 m/s` remaining.
  - **`Iris Deep 1 / 2 / 3`:** `3×` dual-`RA-100` + `RA-2` (`169.4G`) at `8,005 km` equatorial.
  - **`Hestia 1`** (`150.6 × 145.2 km`, `0.09°`): `3,196/4,320` LF | `3,935/5,280` Ox | `2,141/2,605` MP | `10,300` EC | `820/6,400` Snacks | `1054.8/2,100` Soil (`100%` closed-loop) | **`988.2` Lab Data (`~4,940` sci queued)** + `1.2` stored | `4` crew (`Leested`, `Jouki`, `Lagergee`, `Munbro`).
  - **`Ares 1`** (solar orbit): `0 m/s`, `Landed on Duna` stamp intact.
  - **`Argus 4`** (`230.9 × 230.2 km`, `84.0°` polar Kerbin).
  - **Minmus:** `Iris-Minmus 1/2/3`, `Argus-Minmus`, `Vigilance 1`, `Orion 1/2` descent stages & BG station.
  - **Mun:** `Iris-Mun 1/2/3` (`800 km`), `Iris-Mun Mapper` (`100 km`), `Selene 6 Rover`, `Artemis 2` BG seismic station (`-12.959°S, +143.039°E`), **`Artemis 3` RTG-powered `Ionographer PD-22` surface cluster (`Midland Craters`, `24/7` auto-transmitting)**, `Artemis 3` `Phoebe 3` descent stage (`East Farside Crater`).
- **Completed & Archived (`missions/archive/`):** `Castor 0–8`, `Pollux 1`, `Hestia 1`, `Hestia Crew 1`, `Hestia Exp 1–5`, `Hestia Refit 1`, `Hestia Depot 1`, `Pollux Tug Depot`, `Artemis 1–3` (**`artemis_3.py`**, **`artemis_3_phoebe.py`**, **`artemis_3_s2_disposal.py`**), `Hestia Hab 1`, `Hestia Supply 1`, `Athena FT-1`, `Athena FT-2`, `Hermes 2`, `Hermes 3`, **`Hermes 4`** (`hermes_4.py`), `Iris-Mun`, `Selene 6`, `Argus 4`, `Cadmus-Minmus`, `Vigilance 1`, `Ares 1`, `Daedalus 1`, `Daedalus 2`, `Orion 1`, `Helios FT-1`, `Orion 2`, `Iris-Deep`, `Sisyphus 1`, `Ares 2`, `Argus Duna Ike`, `Phoebe 3 FT-1`, `Phoebe 3 FT-2`.

## What Was Built, Flown & Fixed This Session (`2026-12-19`)
1. **Fleet Architecture Decision (Confirmed Across All `47` Stock + OPM + MPE Bodies):**
   - Verified direct-return Δv, Kerbin `70 km` entry speed, and one-way TOF across all `47` installed bodies. Confirmed **Snacks / transit time** (`54 d` solo vs `302 d` Duna / `2.64 yr` Jool / `15.5 yr` Urlum) is the real interplanetary wall, not Δv.
   - Locked split: stick with proven **`Athena 2` + `Phoebe 3`** for Mun/Minmus (no cislunar station); for future crewed interplanetary flights (after probes scout comms/atmosphere/landing), fly a **closed-loop Interplanetary Transit Station ("Mothership")** carrying a small reentry pod (NASA DRA 5.0 / DST model).
2. **`Artemis 3` Abort & Root-Cause Fixes (Hardcore Save — Zero Crew Lost):**
   - Unmodified `Kronos 1` ran dry `14.4 m/s` short of Mun TLI (`827` vs `845.3 m/s`) because `tools/inspect_craft.py` had a cross-stage fuel-pool bug that walked across `fairingSize3` into `Phoebe 3`'s tanks and summed `7.31 t` of orphan `Oxidizer` into S2 `Vulture` (`LCH4/Ox`), fabricating `+465 m/s` phantom Δv (`2,514` vs `2,049 m/s` real).
   - Manual Kerbin return lost `HeatShield2` on Pass #1; crew skipped out to `488.0 × 32.4 km` and used `Pandora`'s built-in `0.8 kN` RCS (`~39 m/s` at Ap) to stabilize in permanent **`488.0 × 85.3 km`** orbit.
   - **Verified Fixes Landed:**
     - `tools/inspect_craft.py` + `mc/server/smoke_test.py`: blocked fuel across `is_fairing` and bidirectional `EnginePlate` edges + implemented stoichiometric per-propellant burn times (`Artemis 3` Stage 9 now reports true `45.51 t / 2,049 m/s`), with regression tests passing.
     - `fsw/maneuver.py`: switched KER pre-burn guard to `max(total_delta_v)` and added `6.0 s` post-ignition flameout stall detection -> `BurnedOut`.
     - `.agents/skills/ksp-reference/SKILL.md`: corrected LES rule (`LaunchEscapeSystem` has no `Disable Staging` toggle in KSP; park at top of stack + bind Abort AG).
     - `.agents/skills/oops-delegation/SKILL.md`: added Stage 4 propellant-mass reconciliation (`> 5%` = `NO-GO`) and docked crossfeed/flow-priority checks.
     - `MODS.md` (`673b7e8`): documented `ScienceJr_Dark.cfg` in Section 1.
3. **`Hermes 4` Uncrewed Rescue (`missions/archive/hermes_4.py`) — 100% Success:**
   - Uncrewed `Athena 2` (`0/4` crew, no LES) on `Atlas 2` (`134.58 t`, `3,910 m/s` booster + `2,600 m/s` CSM) launched to `122 km` LKO, separated & deorbited S2 cleanly, rendezvoused and auto-docked nose-to-nose (`dockingPort2`) onto stranded `Artemis 3` (`488 × 85.3 km`), evacuated **Jeb, Bill, Bob, and Valentina**, circularized at `122 km`, and splashed down gently at `5.6 m/s` (`screenshots/20261219_154624_Hermes_4`).
   - **Empirical KSC Reentry Calibration:** `Athena 2` from `122 km` LKO landed `26.8°` west of target (`lon -100.64°` vs `-73.80°` target with `+9.0°` pre-sep bias) -> **`Athena 2` actual SM-sep drag shift is `35.4°`** (use **`sm_sep_bias_deg=35.0`** on future `Athena 2` LKO KSC reentries).

4. **`Artemis 3` Re-Fly on Stretched `Kronos 1B` (`missions/archive/artemis_3*.py`) — 100% Mission Success (`+1,140.9` direct sci + `988.2` `Hestia 1` Lab Data):**
   - Stretched `Kronos 1B` (`+1× S3-7200` on S1 -> `4,535 m/s` true Vac) carried `Athena 2 + Phoebe 3` to Mun `347.6 × 35.0 km`, T&D + circularize to `35 km`.
   - `Phoebe 3` completed the one-way `70.5 km` SW->NE **`4`-untouched-biome Mun `H4` hopper campaign** (`Midland Craters` + `24/7` RTG `Ionographer PD-22` -> `Midlands` -> `Highlands` -> `East Farside Crater`), reverse-transferred all `120 LF` back into Ascent (`1,485 m/s` FITH liftoff), `20 -> 35 km` upward LOR hard-dock to `Athena 2`.
   - Returned to `Hestia 1` (deposited Set 1 -> Lab `136.2 -> 988.2` data = `~4,940` sci queued), splashed down/landed cleanly with `36` Copy #2 experiments (`+1,140.9` sci -> **`1,580.2` sci banked**!).
   - **Operational lessons to carry forward:**
     - On `Athena 2` expeditions, strictly keep [orion_2.py](file:///home/schau/code/ksp/missions/archive/orion_2.py)'s split (`Kronos` S2 = LKO + transfer + disposal; `Athena 2` = target capture + return).
     - `Athena 2` KSC `sm_sep_bias_deg` is bracketed between `+9°` (too far west on `Hermes 4`) and `+35°` (too far east on `Artemis 3`) — use **`~20–22°`** next flight.
     - Pass **`collect_science=False`** to `reenter_and_land(...)` on crewed capsules so `Collect All` doesn't pull science out of `Pandora` into an exterior `ScienceBox`.

## Next Session Plan
1. **R&D Tech Unlock Spree (`1,580.2` sci banked + `~4,940` sci cooking in `Hestia 1` Lab):**
   - Run a `Mod & Part Auditor` (`tools/parts.py --next --steps 2`) to pick the best nuclear/cryo/deep-space/station/ISRU nodes for Duna and outer planets!
2. **Priority #1 (`Y22 D355` Duna Window — `~120` days out) — Duna Probes & First Crewed Interplanetary Transit Station (`Ares 3/4`):**
   - Finish active Duna probe/rover contracts (`Explore Duna (Probe)` Return Home `+$1.22M`, `Land on Duna`, `Land a rover on Duna`) with small probes first, then design our first closed-loop **Interplanetary Transit Station ("Mothership")** + Duna lander + lightweight reentry pod.
3. **Optional Side Quest — Real-Life `Artemis II` (`SLS Block 1 + Orion`):** Ready in Craft Studio ([artemis_2_sls.json](file:///home/schau/code/ksp/docs/blueprints/artemis_2_sls.json)).
