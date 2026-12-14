# OOPS Session Handoff

## Career State
- **Save rules:** Hardcore — `No Reverts`, `enableGroundStations = False` (**KSC L3 `250G` DSN** + Iris relays), `requireSignalForControl = True`, `plasmaBlackout = True`. (`Snacks` `loseFundsWhenHuntry = False` verified; `canStarveToDeath = False`.)
- **KSC Facilities:** Runway / Tracking Station / Launch Pad / R&D / Mission Control / Astronaut Complex Level 3; VAB / SPH Level 2 (`255` parts).
- **Resources (`persistent.sfs`):** **`$3,139,505` funds** | **`1,234.4` science banked** (`57/151` tech nodes unlocked — `Aerospace Tech` `1,000` sci / `R.A.P.I.E.R.` + `S.C.I.M.I.T.A.R.` buyable immediately; **`Hestia 1` `PMA-4 'Nature'` lab now holds `554.1` Data (`~2,770` sci cooking) + `99.0` stored -> `~4,103.4` total science pipeline**, >2× the `1,850` sci needed for `Aerospace Tech` + `Heavy Aerodynamics` (`Mk3`) + `Experimental Aerodynamics` (`Big-S` + `Mk4`)!) | **`766.7` rep** | `72` vessels (`8` Debris).
- **Roster (`12` Kerbals):**
  - **At KSC (`8` Available):** `Jeb` (Pilot), `Val` (Pilot), `Bill` (Engineer), `Bob` (Scientist), `Munbro` (Pilot), `Lagergee` (Engineer), `Leested` (Scientist), `Jouki` (Scientist). *(OG 4 just returned safely from `Orion 1` Minmus orbit XP!)*
  - **On `Hestia 1` (`4` Assigned — `SSOneYear` 1-year timer DONE):** `Podrod` (Pilot), `Rodbree` (Engineer), `Sivey` + `Doodry` (`2/2` Scientists cooking `554.1` Data = `~2,770` sci in `PMA-4 'Nature'` lab).
- **Active contracts (`3`):**
  - **KARA `Explore Minmus (Crew)`** (`+$750k` adv; `[OK]` Crew `>= 2`, `[OK]` `Fly By Minmus`, remaining: `Land on Minmus`, `Return Home`) — ready for **`Orion 2`** (`Bob` + `Bill` landing in proven `Phoebe 1`).
  - **`Live for One Year in Space` (`SSOneYear`):** `[OK]` 1-year stay completed; bring `Podrod`, `Rodbree`, `Sivey`, `Doodry` home to Kerbin to close (`+$90k`, `+3` sci).
  - **KARA `Explore Duna (Probe)`:** `[OK]` `Fly By Duna`, `[OK]` `Land on Duna`, remaining: **`Return Home`** (`+$1,218,750`, `+38` sci — open for future Claw rescue of `Ares 1` in solar orbit OR `Ares 2`).
- **In Orbit / Deep Space:**
  - **`Hestia 1`** (`151.1 × 145.5 km`, `0.1°`): `3,534/4,320` LF | `4,283/5,280` Ox | `2,217/2,605` MP | `10,300/10,300` EC | `1,655/6,400` Snacks | `990/2,100` Soil (`100%` closed-loop biosphere) | **`554.1` Lab Data (`~2,770` sci) + `99.0` stored** | `4` crew + parked `3`-seat `Mk1-3` lifeboat + `Pollux 1` tug.
  - **`Ares 1`** (`ESCAPING` Duna -> solar orbit): `0 m/s`, `1,500/1,500` EC, `200/200` Ablator, `RC.stack` packed, `Landed on Duna` stamp intact.
  - **`Argus 4`** (`230.9 × 230.2 km`, `84.0°` polar): Kerbin SCANsat mapper.
  - **Minmus:** `Iris-Minmus 1/2/3` (`400 km` equilateral `RA-2`), `Argus-Minmus` (`46.5 km` polar SCANsat), `Vigilance 1` (rover on Lesser Flats), **`Orion 1` `Phoebe 1` Descent Stage monument** on `Great Flats` (`+0.01, -98.49`).
  - **Mun:** `Iris-Mun 1/2/3` (`800 km` equilateral `RA-2`), `Iris-Mun Mapper` (`100 km` polar SCANsat), `Selene 6 Rover` (Highlands), `Artemis 2` Landing Site (Lowlands, Breaking Ground 6-unit station + flag).
- **Completed & Archived (`missions/archive/`):** `Castor 0–8`, `Pollux 1`, `Hestia 1`, `Hestia Crew 1`, `Hestia Exp 1–4`, `Hestia Refit 1`, `Hestia Depot 1`, `Pollux Tug Depot`, `Artemis 1–2`, `Hestia Hab 1`, `Hestia Supply 1`, `Athena FT-1`, `Athena FT-2`, `Hermes 2`, `Hermes 3`, `Iris-Mun`, `Selene 6`, `Argus 4`, `Cadmus-Minmus`, `Vigilance 1`, `Ares 1`, `Daedalus 1`, **`Daedalus 2`**, **`Orion 1`** (`orion_1.py`, `orion_1_s2_disposal.py`, `orion_1_phoebe.py`).

## What Was Built, Flown & Proven This Session (`0725b5a` -> current)
1. **FSW V4 / V4.1 & Craft Studio V4 / V4.1 (`2a03463`):**
   - Automatic `1 Hz` sim-time JSONL flight recorder (`fsw/recorder.py`) for both aircraft (`fsw/aircraft.py`) and rockets (`fsw/ascent.py`), horizon attitude fix (`v.flight()`), risk-tiered `AeroWarpGovernor` (`4x` high cruise, `3x` high climbs/descents, `2x` high turns & outer glideslope, `1x` low/gear/final/takeover + 2-hit oscillation ratchet), live `ETA`, behavior vs debug-biome event pins, and tuned `island_09` + `ksc_09` gates.
   - Craft Studio V4/V4.1 **Flight Replay (`F`)**: 3D Tacview ribbon + ground curtain, 3° glideslope cones, synced Aircraft/Rocket SVG charts, `Biomes (debug)` toggle, per-landmark toggles, 8-pass screen-space label de-overlapping + leader lines, and `mc.py` `[FLT]` deep-links.
2. **`Daedalus 2` Western Continental Survey (`missions/archive/daedalus_2.py`):**
   - Reused `SPH/Daedalus 1` (`65%` main brakes): `~290 km` western mountains loop at `5,800 m`, pitch-black night IFR autoland on `KSC Runway 27` (`-0.4 m/s`, zero wobble, `472.6/560` LF left, `$70` net cost, `+44.8` sci, `logs/flights/daedalus_2_20261214_091841.jsonl`).
3. **`Phoebe 1` Reusable 2-Stage Lander & `Orion 1` Apollo 10 Minmus LOR ([reports/orion_1.md](reports/orion_1.md)):**
   - Designed (`docs/blueprints/phoebe_1.json`), built (`VAB/Phoebe 1`, `45` parts, `9.58 t` wet, `1,303 m/s` Descent + `1,036 m/s` Ascent, `OKTO2` + `20 kNm` RW + `70 MP` + `2× ScienceBox` in `Mk2` side slots), and `$0` pad-tested separation & ladders.
   - Flew **`Orion 1`** (`Kronos 1` S-IVB + `Athena 2` w/ OG 4 + uncrewed `Phoebe 1`): `4,076 kN` liftoff (recorded `Orion_1_20261214_113830.jsonl` in Craft Studio V4) -> `Kronos 1` S2 Minmus TMI (`1,424 m/s` in LKO, `Pe -51 km` free Apollo S-IVB impact!) -> post-TMI Transposition & Docking -> `85.00°` polar Minmus capture + dual-copy `25 km` Low & `45 km` High sweeps -> autonomous `Phoebe 1` `-0.1 m/s` `90.0°` touchdown on `Great Flats` -> dual surface science -> clean `EP-18`/`Spark` liftoff -> Minmus LOR hard dock (`0.35 m/s`) -> `Phoebe 1` `Pe -5 km` impact -> `203 m/s` aligned polar TEI -> `6,000 km` Ap capture + `eq_highest_ad` plane change -> `120 km` LKO -> `Hestia 1` EVA `ScienceBox #2` transfer (`PMA-4 'Nature'` lab jumped `48.7 -> 554.1` Data = `~2,770` sci!) -> `369 m/s` spare -> `RC.stack` `2.19 km` mountainside touchdown (`6 m/s`).
   - Closed **`First Crewed Orbit of Minmus`**, reached **`$3.14M` funds** and **`1,234.4` banked / `~4,103` total science**.

## Next Session Plan
1. **Unlock Spaceplane Tech & Build First `Daedalus` Orbital SSTO (`Hestia 1` `SSOneYear` Crew Return):**
   - `1,234.4` banked sci already unlocks **`Aerospace Tech` (`1,000` sci -> `CR-7 R.A.P.I.E.R.` + `AE-2B S.C.I.M.I.T.A.R.`)** immediately; transmitting `~620` cooked sci from `Hestia 1`'s `554.1`-data lab unlocks **`Heavy Aerodynamics` (`300` -> `Mk3`)** + **`Experimental Aerodynamics` (`550` -> `Big-S` wet wings + `Mk3 Passenger` + `Mk4`)** too!
   - Draft & Wind-Tunnel verify our first `Mk2`/`Mk3` + `Big-S` + `S.C.I.M.I.T.A.R.` crew SSTO, dock with `Hestia 1`, flush lab science, bring `Podrod`, `Rodbree`, `Sivey`, and `Doodry` home (closing `SSOneYear`), and prove `KRPC.Trajectories` eastbound `ksc_09` runway reentry.
2. **`Orion 2` — Crewed Minmus Landing (`Bob` + `Bill` in `Phoebe 1` -> closes KARA `Explore Minmus (Crew)`):**
   - Apply all `Orion 1` lessons learned:
     - **Park `Athena 2` at `45 km` and launch `Phoebe 1` into `20 km`** (MechJeb Rendezvous only burns upward, never dipping toward Minmus's `5.7 km` peaks!).
     - **Wait on surface (`<= 5.6 h`) for zero-plane-change polar launch window** (`|r_hat · h_hat| < sin(1.5°)`).
     - **Sweep Space High (`45 km`) -> Space Low (`25 km`)** (or `25 -> 45 km` LOR park) without altitude yo-yos, and use **`100 m`** EVA standoff (or hard-dock once no `NewVessel` contract is active).
     - **Quick `Phoebe 2` / `Athena 3` polish:** add an always-on `Communotron 16-S` omni on `Phoebe` Ascent Stage + mount `Athena`'s Magnetometer externally outside `FL-T6000`.
3. **Future Tooling — OOPS Mission Control V5:**
   - Unify `mc.py` TUI + Craft Studio + real-time streaming 3D flight telemetry (WebSocket) into a single **OOPS Mission Control** web app (drafts, Wind Tunnel, live telemetry, and mission runner).
   - **Multi-tab concurrent mission runner & per-mission live log streams:** Allow spawning and monitoring multiple mission scripts simultaneously across browser tabs (e.g., `orion_1.py` paused at handover while `orion_1_s2_disposal.py` or `orion_1_phoebe.py` runs in a sibling tab) with independent log streams so concurrent scripts never clobber a single `logs/latest.log`.
