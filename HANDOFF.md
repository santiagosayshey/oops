# OOPS Session Handoff

## Career State
- **Save rules:** Hardcore — `No Reverts`, `enableGroundStations = False` (**KSC L3 `250G` DSN** + `Iris-Deep` `3× 169.4G` ring + `Iris-Duna` `3× 100G` ring + local Iris relays), `requireSignalForControl = True`, `plasmaBlackout = True`. (`Snacks` `loseFundsWhenHuntry = False` verified; `canStarveToDeath = False`.)
- **Engine & Mod State (`2026-12-18`):** **KSP Retooled `1.13.0.11134` (Unity 6.7)** with `-popupwindow -force-d3d12`, **FSR 4.1.2 Balanced** (`RX 9070 XT`), Scatterer TAA/SMAA disabled (`68` CKAN mods in `MODS.md`). Added local ReStock Dark variant for 1.25 m inline `SC-9001 Science Jr.` in `GameData/OOPS_Patches/ScienceJr_Dark.cfg` + `Textures/restock-materialbay-125-dark.png` (matching `FL-T200 Dark`, interior bay `Mat[1..5]` untouched). Pre-Retooled backup at `/home/schau/ksp_backups/oops_pre_retooled_2026-12-16.tar.gz`.
- **Live / Cached Career Telemetry (`Y22 D226 04:33`):** **`$4,012,608` funds** | **`400.5` sci** (`69/145` nodes) | **`816.8` rep** | `Hestia 1` (`4` crew, `100%` closed-loop Snacks, `136.2` Lab Data / `~681` sci cooked) | All `8` available crew healthy (Jeb, Bill, Bob, Val rescued from `Artemis 3` via `Hermes 4`).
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
  - **`Hestia 1`** (`150.6 × 145.2 km`, `0.09°`): `3,196/4,320` LF | `3,935/5,280` Ox | `2,141/2,605` MP | `10,300` EC | `820/6,400` Snacks | `1054.8/2,100` Soil (`100%` closed-loop) | `136.2` Lab Data (`~681` sci) + `1.2` stored | `4` crew (`Leested`, `Jouki`, `Lagergee`, `Munbro`).
  - **`Ares 1`** (solar orbit): `0 m/s`, `Landed on Duna` stamp intact.
  - **`Argus 4`** (`230.9 × 230.2 km`, `84.0°` polar Kerbin).
  - **Minmus:** `Iris-Minmus 1/2/3`, `Argus-Minmus`, `Vigilance 1`, `Orion 1/2` descent stages & BG station.
  - **Mun:** `Iris-Mun 1/2/3` (`800 km`), `Iris-Mun Mapper` (`100 km`), `Selene 6 Rover`, `Artemis 2` BG seismic station (`-12.959°S, +143.039°E`, solar-powered — `~63.6 / 168.0` sci collected after `FT-1` + `FT-2` impacts, **`~104` sci still available** via daylight S-IVB impact).
- **Completed & Archived (`missions/archive/`):** `Castor 0–8`, `Pollux 1`, `Hestia 1`, `Hestia Crew 1`, `Hestia Exp 1–5`, `Hestia Refit 1`, `Hestia Depot 1`, `Pollux Tug Depot`, `Artemis 1–2`, `Hestia Hab 1`, `Hestia Supply 1`, `Athena FT-1`, `Athena FT-2`, `Hermes 2`, `Hermes 3`, **`Hermes 4`** (`hermes_4.py`), `Iris-Mun`, `Selene 6`, `Argus 4`, `Cadmus-Minmus`, `Vigilance 1`, `Ares 1`, `Daedalus 1`, `Daedalus 2`, `Orion 1`, `Helios FT-1`, `Orion 2`, `Iris-Deep`, `Sisyphus 1`, `Ares 2`, `Argus Duna Ike`, `Phoebe 3 FT-1`, `Phoebe 3 FT-2`.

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

## Next Session Plan
1. **Priority #1 — `Artemis 3` Re-Fly on Stretched `Kronos 1B` (`+1× Kerbodyne S3-7200 Tank` LF/Ox on Stage 1):**
   - Active scripts already authored, audited, and lint-clean in `missions/`: [artemis_3.py](file:///home/schau/code/ksp/missions/artemis_3.py) (update `sm_sep_bias_deg=35.0` before flight), [artemis_3_phoebe.py](file:///home/schau/code/ksp/missions/artemis_3_phoebe.py) (`70.5 km` one-way SW->NE 4-biome Mun `H4` hopper: `Midland Craters -> Midlands -> Highlands -> East Farside Crater` + `20 km` upward Mun LOR), and [artemis_3_s2_disposal.py](file:///home/schau/code/ksp/missions/artemis_3_s2_disposal.py) (daylight BG seismic impact near `Artemis 2`, `+104.4` sci left).
   - Verify the stretched `Kronos 1B` `Artemis 3` `.craft` via our fixed `tools/inspect_craft.py` (confirm `S1 SL TWR >= 1.25`, `S2 Vac TWR >= 0.85`, true `S1+S2 >= 4,600 m/s`, `Abort Group: OK`, `4` crew in `Athena 2`, `0` crew in `Phoebe 3`, optional `0.21 t` `Ionographer PD-22` kit in `CargoStorageUnit`), run Stage 4 quick re-check, and fly!
   - Clean up any remaining `Artemis 3` 6-part hulk / spent `Artemis 3 Ship` S2 in Tracking Station if still orbiting Kerbin.
2. **Priority #2 (`Y22 D355` Duna Window) — Duna Probe Completion & First Crewed Interplanetary Transit Station (`Ares 3/4`):**
   - Finish active Duna probe/rover contracts (`Explore Duna (Probe)` Return Home `+$1.22M`, `Land on Duna`, `Land a rover on Duna`), then design the closed-loop Duna Transit Station + small return pod.
3. **Optional Side Quest — Real-Life `Artemis II` (`SLS Block 1 + Orion`):** Ready in Craft Studio ([artemis_2_sls.json](file:///home/schau/code/ksp/docs/blueprints/artemis_2_sls.json)).
