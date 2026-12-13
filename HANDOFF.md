# OOPS Session Handoff

## Career State
- **Save rules:** Hardcore — `No Reverts`, `enableGroundStations = False` (**KSC L3 `250G` DSN** + Iris relays), `requireSignalForControl = True`, `plasmaBlackout = True`. (`Snacks` `loseFundsWhenHuntry = False` verified; `canStarveToDeath = False`.)
- **KSC Facilities:** **Runway Level 3** (upgraded this session — paved, unlimited), **Tracking Station Level 3** (upgraded this session — `250G` DSN), Launch Pad / R&D / Mission Control / Astronaut Complex Level 3, VAB / SPH Level 2 (`255` parts).
- **Resources (`persistent.sfs`):** **`$2,083,879` funds** | **`777.6` science** (`57/151` tech nodes unlocked; `Hestia 1` `PMA-4 'Nature'` holds `48.7` Data = `~244` sci still cooking -> **`~1,021.6` sci total**, already enough for `1,000` sci `Aerospace Tech` / `R.A.P.I.E.R.` once flushed!) | **`737.0` rep** | `72` vessels (`7` Debris).
- **Roster (`12` Kerbals):**
  - **At KSC (`8` Available):** `Jeb` (Pilot), `Val` (Pilot), `Bill` (Engineer), `Bob` (Scientist), `Munbro` (Pilot), `Lagergee` (Engineer), `Leested` (Scientist), `Jouki` (Scientist). *(OG 4 free for Apollo-style `Orion` Minmus!)*
  - **On `Hestia 1` (`4` Assigned — `SSOneYear` 1-year timer DONE!):** `Podrod` (Pilot), `Rodbree` (Engineer), `Sivey` + `Doodry` (`2/2` Scientists in `PMA-4 'Nature'` lab).
- **Active contracts (`2`):**
  - **`Live for One Year in Space` (`SSOneYear`):** `[OK]` 1-year stay completed; bring `Podrod`, `Rodbree`, `Sivey`, `Doodry` home to Kerbin to close (`+$90k`, `+3` sci).
  - **KARA `Explore Duna (Probe)`:** `[OK]` `Fly By Duna`, `[OK]` `Land on Duna`, remaining: **`Return Home`** (`+$1,218,750`, `+38` sci — open for future Claw rescue of `Ares 1` in solar orbit OR `Ares 2`).
- **Notable Offered Contracts:** `MinmusOrbit`, KARA `Explore Minmus (Crew)`, `MoonLandingStay`, `SSCrewRotation`, `FlybyEve`, `Explore Eve (Probe)`, `Explore Duna (Crew)`.
- **In Orbit / Deep Space:**
  - **`Hestia 1`** (`151.1 × 145.5 km`, `0.1°`): `3,534/4,320` LF | `4,283/5,280` Ox | `2,217/2,605` MP | `10,300/10,300` EC | `2,067/6,400` Snacks | `579/2,100` Soil (`100%` closed-loop `1:1` SSPXr `SoilRecycler` biosphere) | `48.7` Lab Data | `4` crew + parked `3`-seat `Mk1-3` lifeboat (`Poodle` safed) + `Pollux 1` tug (`Terrier` safed).
  - **`Ares 1`** (`ESCAPING` Duna -> solar orbit): `0 m/s`, `1,500/1,500` EC, `200/200` Ablator, `RC.stack` packed, all `25` Duna experiments transmitted, `Landed on Duna` stamp intact.
  - **`Argus 4`** (`230.9 × 230.2 km`, `84.0°` polar, `744 m/s` rem): Kerbin SCANsat mapper.
  - **Minmus:** `Iris-Minmus 1/2/3` (`400 km` equilateral `RA-2`), `Argus-Minmus` (`46.5 km` polar SCANsat), `Vigilance 1` (operational rover on Lesser Flats).
  - **Mun:** `Iris-Mun 1/2/3` (`800 km` equilateral `RA-2`), `Iris-Mun Mapper` (`100 km` polar SCANsat), `Selene 6 Rover` (Highlands), `Artemis 2` Landing Site (Lowlands, Breaking Ground 6-unit station + flag).
- **Completed & Archived (`missions/archive/`):** `Castor 0–8`, `Pollux 1`, `Hestia 1`, `Hestia Crew 1`, `Hestia Exp 1–4`, `Hestia Refit 1`, `Hestia Depot 1`, `Pollux Tug Depot`, `Artemis 1–2`, `Hestia Hab 1`, `Hestia Supply 1`, `Athena FT-1`, `Athena FT-2`, `Hermes 2`, `Hermes 3`, `Iris-Mun`, `Selene 6`, `Argus 4`, `Cadmus-Minmus`, `Vigilance 1`, `Ares 1`, **`Daedalus 1`**.

## What Was Built, Fixed & Learned This Session (`51c68ee` -> current)
1. **OOPS Craft Studio V1–V3 (`studio/`, `tools/mu_parser.py`, `tools/studio_server.py`, `tools/aero_sim.py`, `tools/blueprint.py`, `mc.py`):**
   - **2D & 3D Real `.mu` Viewer:** Pure-Python KSP `.mu` binary mesh parser (`0` fallbacks across `1,722` indexed stock/ReStock/NearFuture parts, real `CoMOffset`/`CoLOffset`, per-instance `ModulePartVariants`/`B9PartSwitch`/`ModuleDynamicNodes`/`ModuleJettison` shrouds, revolved `ModuleProceduralFairing` clamshell shells + unused truss hiding, and 9-sample `.mu`/skinned animations for bays, solar arrays, dishes, magnetometers, SCANsat radars, airbrakes, and landing gear).
   - **5-Body 144 Hz Wind Tunnel & Aero Lab:** `Kerbin`, `Laythe`, `Duna`, `Eve`, and exact OPM `Tekto` atmospheres; `DRAG_CUBE` / `velCurve` / `atmCurve` / `ModuleGimbal` / RW solver (`30×` cached `ConditionCache` for 144 Hz); single-draw-call 3D streamlines with wing downwash & tip vortices; live pivoting control-surface & per-bell gimbal hinges; KSP-native `WASD` (Pitch/Yaw) + `QE` (Roll) + `Space` (Afterburner) real-time controls (`T` to enter/exit).
   - **Mission Control TUI (`mc.py`):** Auto-starts/reuses `tools/studio_server.py` (`:8765`, clean `SIGTERM`/exit teardown), adds right-hand `STUDIO · CRAFTS & DRAFTS` pane (`s`, `Enter`/`o`, `u`, `g`, `v`), plus offline CLI craft audit `--inspect-craft "<SPH|VAB>/<name>"` (fixed `ModuleWheelBase` `frictionMultiplier` parsing too!).
   - **Drafts & Delegation:** Created `docs/blueprints/daedalus_1.json` + **`docs/blueprints/viper_f16.json`** (`Daedalus X-16 "Viper"`, `6.36 t`, `Panther` `10°` vectoring, Mach `2.87` at `10 km`); updated `AGENTS.md` (primary `mc.py` + Craft Studio workflow) and added **`Draft Blueprint Author`** template to `.agents/skills/oops-delegation/SKILL.md`.
2. **Autonomous Aircraft FSW (`fsw/aircraft.py`, `fsw/craft.py`, `fsw/mission.py`, `fsw/science.py`):**
   - Added thin MechJeb `AircraftAutopilot` + `AircraftApproach` wrappers: `takeoff_runway()`, `cruise_to_coords()`, `align_approach_gate()` (`RUNWAY_GATES`: `island_09`, `ksc_27`, `ksc_09`, `island_27`), `autoland_runway()`, and `check_pilot_takeover()` (instant `<= 0.15 s` in-game release on `T`/SAS or `Backspace`/Abort).
   - **Verified `MechJeb2.dll` IL Contract:** `KRPC.MechJeb` writes raw reflection fields; `Drive()` gates **all** pitch output on `VertSpeedHoldEnabled == true` (even under `AltitudeHold`) and **all** roll output on `RollHoldEnabled == true` (under `HeadingHold`).
   - Added `ATMOSPHERE = "atmosphereAnalysis"`, empty-data shielded warning guard, and duplicate-subject `COLLECT` dump in `fsw/science.py`; registered `missions/archive/daedalus_1.py` in `_CANONICAL_MISSIONS` (`tools/session_brief.py`).
3. **`Daedalus 1` Maiden Program Completed & Reported ([reports/daedalus_1.md](reports/daedalus_1.md)):**
   - Upgraded Runway & Tracking Station to **Level 3**; Take 1 safely aborted & recovered on grass via instant `T` takeover (`+16.0` sci); Take 2 completed full autonomous KSC -> Island Airfield (`-0.2 m/s` VS) -> KSC Runway `27` (`-0.3 m/s` VS) round-trip burning only `52.9 / 560` LF (`$554` net cost, `+59.2` sci -> **`777.6` banked**).

## Next Session Plan
1. **Craft Studio V4 — 3D Flight-Data Recorder & Launch/Approach Replay (Planes & Rockets):**
   - Add a `1 Hz` JSONL flight recorder (`t, lat, lon, alt, agl, hspd, vs, hdg, pitch, roll, throttle, fuel, phase`) in `fsw/aircraft.py` and `fsw/ascent.py` so both **aircraft missions** and **orbital rocket launches** render as a 3D Tacview-style flight-path ribbon (plus post-flight altitude/speed/glideslope/gravity-turn SVG charts) inside Craft Studio and `mc.py`.
2. **`fsw/aircraft.py` Polish + Next `Daedalus` Flights:**
   - Wire `Smart A.S.S. Surface` for dead-straight heavy-SSTO ground rolls, raise `island_09` gate slightly (`~13–14 km` / `1,200 m`) to skip procedure turns, and dial main gear brakes to `60–70%` for zero-wobble rollouts.
   - Build & fly **`Daedalus X-16 "Viper"`** (Mach `2.8` Desert Airfield sprint) or **`Daedalus 2`** (crewed biome-hopper for `Grasslands`/`Highlands`/`Mountains` science).
3. **`Orion` — Crewed Minmus Program (Apollo-style LOR):**
   - Accept `MinmusOrbit` + KARA `Explore Minmus (Crew)` (`Jeb`, `Val`, `Bill`, `Bob` free at KSC); draft & fly `Athena` CSM + dedicated 2-stage Minmus LEM (`~1,500–2,500+` sci -> unlocks `R.A.P.I.E.R.`, `Big-S` wet wings, `Mark IV`, inline RGUs, and Minmus ISRU).
4. **First `Daedalus` Orbital Spaceplane / SSTO & `Hestia 1` `SSOneYear` Crew Return (`+$90k`, `+3` sci):**
   - Either fly an `Atlas 2`-launched `Dream Chaser` mini-shuttle or our first `R.A.P.I.E.R.` SSTO to dock with `Hestia 1`, bring `Podrod`, `Rodbree`, `Sivey`, and `Doodry` home, and prove `KRPC.Trajectories` orbital-to-runway `ksc_27` reentry.
