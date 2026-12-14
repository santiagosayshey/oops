# OOPS Session Handoff

## Career State
- **Save rules:** Hardcore — `No Reverts`, `enableGroundStations = False` (**KSC L3 `250G` DSN** + Iris relays), `requireSignalForControl = True`, `plasmaBlackout = True`. (`Snacks` `loseFundsWhenHuntry = False` verified; `canStarveToDeath = False`.)
- **KSC Facilities:** Runway / Tracking Station / Launch Pad / R&D / Mission Control / Astronaut Complex Level 3; VAB / SPH Level 2 (`255` parts).
- **Resources (`persistent.sfs`):** **`$4,074,699` funds** (`+$964,896` net gain on `Orion 2`) | **`1,319.9` science banked** (`+1,021.9` immediate from `Orion 2`, incl. `+126.0` seismic impact + `+34.3` BG telemetry; `60/151` tech nodes unlocked; **`Hestia 1` `PMA-4 'Nature'` lab maxed at `989.8` Data (`~4,949` sci cooking) + `107.6` stored** + `~8` overflow experiments staged in airlock) | **`804.6` rep** (`+37.9`) | `85` vessels (`10` Debris).
- **Roster (`12` Kerbals):**
  - **At KSC (`8` Available):** `Jeb` (Pilot), `Val` (Pilot), `Bill` (Engineer), `Bob` (Scientist), `Munbro` (Pilot), `Lagergee` (Engineer), `Leested` (Scientist), `Jouki` (Scientist).
  - **On `Hestia 1` (`4` Assigned — `SSOneYear` 1-year timer DONE):** `Podrod` (Pilot), `Rodbree` (Engineer), `Sivey` + `Doodry` (`2/2` Scientists cooking `989.8` Data = `~4,949` sci in `PMA-4 'Nature'` lab).
- **Active contracts (`2`):**
  - **`Live for One Year in Space` (`SSOneYear`):** `[OK]` 1-year stay completed; bring `Podrod`, `Rodbree`, `Sivey`, `Doodry` home to Kerbin to close (`+$90k`, `+3` sci).
  - **KARA `Explore Duna (Probe)`:** `[OK]` `Fly By Duna`, `[OK]` `Land on Duna`, remaining: **`Return Home`** (`+$1,218,750`, `+38` sci — open for future Claw rescue of `Ares 1` in solar orbit OR `Ares 2`).
- **In Orbit / Deep Space:**
  - **`Hestia 1`** (`150.8 × 145.7 km`, `0.1°`): `3,196/4,320` LF | `3,935/5,280` Ox | `2,203/2,605` MP | `9,485/10,300` EC | `1,653/6,400` Snacks | `378.8/2,100` Soil (`100%` closed-loop biosphere) | **`989.8` Lab Data (`~4,949` sci) + `107.6` stored** (+ `~8` overflow experiments in airlock) | `4` crew + parked `3`-seat `Mk1-3` lifeboat + `Pollux 1` tug.
  - **`Ares 1`** (`ESCAPING` Duna -> solar orbit): `0 m/s`, `1,500/1,500` EC, `200/200` Ablator, `RC.stack` packed, `Landed on Duna` stamp intact.
  - **`Argus 4`** (`230.9 × 230.2 km`, `84.0°` polar): Kerbin SCANsat mapper.
  - **Minmus (`2,983.2 / 3,136.0` sci earned; `9/9` Space Low Crew Reports; `2/9` crewed surface biomes `Flats` & `Lowlands`):** `Iris-Minmus 1/2/3` (`400 km` equilateral `RA-2`), `Argus-Minmus` (`46.5 km` polar SCANsat), `Vigilance 1` (rover on Lesser Flats), `Orion 1` `Phoebe 1` Descent Stage monument (`Great Flats`, `+0.01, -98.49`), **`Orion 2` `Flats` Breaking Ground station + flag** (`-0.00, -42.00` — active `Grand Slam Passive Seismometer` & `Go-ob ED`), **`Orion 2` `Phoebe 2` Descent Stage monument + flag** (`Lowlands` rim, `+0.16, +168.18`).
  - **Mun:** `Iris-Mun 1/2/3` (`800 km` equilateral `RA-2`), `Iris-Mun Mapper` (`100 km` polar SCANsat), `Selene 6 Rover` (Highlands), `Artemis 2` Landing Site (Lowlands, Breaking Ground 6-unit station + flag).
- **Completed & Archived (`missions/archive/`):** `Castor 0–8`, `Pollux 1`, `Hestia 1`, `Hestia Crew 1`, `Hestia Exp 1–4`, `Hestia Refit 1`, `Hestia Depot 1`, `Pollux Tug Depot`, `Artemis 1–2`, `Hestia Hab 1`, `Hestia Supply 1`, `Athena FT-1`, `Athena FT-2`, `Hermes 2`, `Hermes 3`, `Iris-Mun`, `Selene 6`, `Argus 4`, `Cadmus-Minmus`, `Vigilance 1`, `Ares 1`, `Daedalus 1`, `Daedalus 2`, `Orion 1`, `Helios FT-1`, **`Orion 2`** (`orion_2.py`, `orion_2_s2_disposal.py`, `orion_2_phoebe.py`).

## What Was Built, Flown & Proven This Session (`41c07f0` -> current)
1. **Helios FT-1 FSW & Mission Control V5 Polish (`41c07f0`):**
   - Explicitly cleared MechJeb `limit_to_max_dynamic_pressure` / thrust limiters on aircraft/SSTO launch (`fsw/aircraft.py`), held Smart A.S.S. Surface rotation pitch until cleanly airborne (`AGL > 10 m`), debounced `mc/server/runner.py` `continue_run()` across consecutive handovers, and added a PNG flush wait in `fsw/photo.py` before WebP archiving.
2. **Smart VAB `Abort` Action-Group Audit (`962f620`):**
   - Upgraded `tools/inspect_craft.py` to audit `LES`/pod detachment, fairing deploy, and core/sustainer engine shutdown on `Abort` action groups and flag fairing-weld hazards.
3. **`Orion 2` — First Crewed Minmus Landing, 2-Biome Hop & `Hestia 1` Lab Max-Out (`86cadec`, [reports/orion_2.md](reports/orion_2.md)):**
   - Upgraded `Phoebe 2` (`55` parts, `11.20 t` wet, `$45,658`) with `SEQ-24` inline `2.5 m` cargo bay (`0.55 t` Breaking Ground + EVA kit), `4× R-11 'Baguette'` external tanks (`1,523 m/s` Descent `Terrier` KER), and solo unbreakable `Communotron 16-S` omni (`1,101 m/s` design / `1,122 m/s` KER Ascent `Spark`).
   - Flew OG 4 (`Jeb`, `Val`, `Bob`, `Bill`) on `Kronos 1` (`100.1 × 99.9 km` LKO -> `237.0 + 907.1 m/s` TMI -> `0.9 m/s` S2 `Pe -4.0 km` Minmus impact), finished `9/9` Minmus Space Low Crew Reports (`Slopes`, `Flats`), and parked `Athena 2` at `45 km` polar.
   - `Bob` and `Bill` flew `Phoebe 2` to **`Flats`** (`-0.00°, -42.00°`, `pitch 90.0°` — first crewed Minmus landing, flag, full Breaking Ground station + `Grand Slam Passive Seismometer`), hopped via `15 km` polar orbit to **`Lowlands` rim** (`+0.16°, +168.18°`, `2,685 m` MSL, `pitch 87.4°`, second flag + dual samples), skipped Hop #2 cleanly at fuel gate (`139.2 LF < 150`), waited `153.3 min` for a `0.05°` zero-plane-change launch window, executed `EP-18`/`Spark` ascent to `20.1 km` and `0.72`-orbit upward LOR hard dock (`39.3 m` -> `0.35 m/s` dock) with `Athena 2`, and impacted the empty Ascent Stage at `Pe -5.0 km` (**`+126.0` seismic science** on the `Flats` seismometer).
   - Returned via `209.9 m/s` polar TEI and `122.5 × 121.3 km` propulsive LKO capture to a `92.5 m` standoff off `Hestia 1` (EVA-maxing `PMA-4 'Nature'` lab at `989.8` Data / `~4,949` sci cooking + `107.6` stored, `~8` overflow experiments in airlock), then landed intact in a Kerbin meadow (`0.69 km` MSL), closing KARA **`Explore Minmus (Crew)`** and **`Plant flag on Minmus.`** (`$4.07M` funds, `1,319.9` sci banked).

## Next Session Plan
1. **`Helios 1` Mission 1 — `Hestia 1` `SSOneYear` 4-Crew Return (`Podrod`, `Rodbree`, `Sivey`, `Doodry`):**
   - Optional quick `SPH/Helios 1` tweak: tuck `1× Advanced Inline Stabilizer` inside `CRG-04` (`+15 kNm` -> `33 kNm`) for snappier vacuum slews.
   - Launch empty (`0/6`), insert at **`122 km` LKO** (`100×` warp ceiling), dock to `Hestia 1`, transmit cooked lab science + feed the `~8` airlock overflow experiments if desired (or rotate fresh Scientists onto `Hestia 1` first to keep cooking `~4,949` sci), board `Podrod`, `Rodbree`, `Sivey`, and `Doodry`, and return to `KSC Runway 09` to close **`Live for One Year in Space`**.
2. **Station Upgrade — Dedicated `Hestia 1` Helios Docking Boom / PMA:**
   - Launch an extended high-clearance forward docking boom/PMA for `Hestia 1` (clear of solar trusses & parked craft) for routine `Helios 1` and future `Mk4` `Helios 2` dockings.
3. **FSW, Craft Studio & MC V5 Hygiene Pass (from `Orion 2` Debrief):**
   - `fsw/landing.py`: add `±3°–5°` basin-centering relief check to `pick_flat_site` so lakebed sites stay clear of `~900 m` bordering ridges during braking.
   - MC V5: strip ANSI escape codes in handover banner UI; fix Craft Studio `.mu` extended ladders, inverted `Illuminator Mk2` lights, and oversized `RFP-1` flags.
   - Standardize future LOR scripts: idempotent `Ap >= 43 km` resume guard, `31 km` Minmus hop orbit (`50×` autowarp), `>= 30 m` pre-slew separation guard in `impact_disposal`, and `TD-12` -> `EP-25`/autostrut S2 stiffening.
4. **Tech Tree Spending & Next Frontier (`1,319.9` sci banked + `~4,949` sci cooking on `Hestia 1`):**
   - Spend banked + cooked `Hestia 1` science toward high-tier propulsion/NERV/cryo/ISRU/`Mk4` SSTO nodes, and choose between **`Ares 1` Solar Claw Rescue / `Ares 2`** (closes KARA `Explore Duna (Probe)`, `+$1.22M`), **3-seat `Phoebe 3` / `Orion 3`** (remaining Minmus/Mun biomes incl. `Poles`), or **Duna crewed prep**.
