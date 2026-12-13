# OOPS Session Handoff

## Career State
- **Save rules:** Hardcore — `No Reverts`, `enableGroundStations = False` (KSC L2 50G + Iris relays), `requireSignalForControl = True`, `plasmaBlackout = True`. (`Snacks` `loseFundsWhenHuntry = False` verified; `canStarveToDeath = False`.)
- **Resources (`persistent.sfs`):** **`$2,988,992` funds** | **`702.4` science** (`57/151` tech nodes unlocked; `Hestia 1` `PMA-4 'Nature'` holds `48.7` Data = `~244` sci still cooking → `~946` sci total) | **`736.8` rep** | `40` vessels (`7` Debris; all `59` old debris cleared!).
- **Roster (`12` Kerbals):**
  - **At KSC (`8` Available):** `Jeb` (Pilot), `Val` (Pilot), `Bill` (Engineer), `Bob` (Scientist), `Munbro` (Pilot), `Lagergee` (Engineer), `Leested` (Scientist), `Jouki` (Scientist). *(OG 4 free for Apollo-style `Orion` Minmus!)*
  - **On `Hestia 1` (`4` Assigned — `SSOneYear` 1-year timer DONE!):** `Podrod` (Pilot), `Rodbree` (Engineer), `Sivey` + `Doodry` (`2/2` Scientists in `PMA-4 'Nature'` lab).
- **Active contracts (`2`):**
  - **`Live for One Year in Space` (`SSOneYear`):** `[OK]` 1-year stay completed during `Ares 1` cruise! Bring `Podrod`, `Rodbree`, `Sivey`, `Doodry` home to Kerbin to close (`+$90k`, `+3` sci).
  - **KARA `Explore Duna (Probe)`:** `[OK]` `Fly By Duna` (`+$562.5k`), `[OK]` `Land on Duna` (`+$718.75k`), remaining: **`Return Home`** (`+$1,218,750`, `+38` sci — open for future Claw rescue of `Ares 1` in solar orbit OR `Ares 2`).
- **Notable Offered Contracts:** `MinmusOrbit`, KARA `Explore Minmus (Crew)`, `MoonLandingStay`, `SSCrewRotation`, `FlybyEve`, `Explore Eve (Probe)`, `Explore Duna (Crew)`.
- **In Orbit / Deep Space:**
  - **`Hestia 1`** (`151.1 × 145.5 km`, `0.1°`): `3,534/4,320` LF | `4,283/5,280` Ox | `2,217/2,605` MP | `10,300/10,300` EC | `2,123/6,400` Snacks | `523/2,100` Soil (`100%` closed-loop `1:1` SSPXr `SoilRecycler` biosphere — verified conserved `2,646` total over `500+` days!) | `48.7` Lab Data | `4` crew + parked `3`-seat `Mk1-3` lifeboat (`Poodle` safed) + `Pollux 1` tug (`Terrier` safed).
  - **`Ares 1`** (`ESCAPING` Duna → solar orbit): `0 m/s` (`0/90` LF), `1,500/1,500` EC, `200/200` Ablator, `RC.stack` packed, all `25` Duna experiments transmitted home, `Landed on Duna` stamp intact. (`Ares 1 Probe` = spent `Atlas 2` S2 drifting in solar orbit.)
  - **`Argus 4`** (`230.9 × 230.2 km`, `84.0°` polar, `744 m/s` rem): Kerbin SCANsat mapper.
  - **Minmus:** `Iris-Minmus 1/2/3` (`400 km` equilateral `RA-2`), `Argus-Minmus` (`46.5 km` polar SCANsat), `Vigilance 1` (operational rover on Lesser Flats).
  - **Mun:** `Iris-Mun 1/2/3` (`800 km` equilateral `RA-2`), `Iris-Mun Mapper` (`100 km` polar SCANsat), `Selene 6 Rover` (Highlands), `Artemis 2` Landing Site (Lowlands, Breaking Ground 6-unit station + flag).
- **Completed & Archived (`missions/archive/`):** `Castor 0–8`, `Pollux 1`, `Hestia 1`, `Hestia Crew 1`, `Hestia Exp 1–4`, `Hestia Refit 1`, `Hestia Depot 1`, `Pollux Tug Depot`, `Artemis 1–2`, `Hestia Hab 1`, `Hestia Supply 1`, `Athena FT-1`, `Athena FT-2`, `Hermes 2`, `Hermes 3`, `Iris-Mun`, `Selene 6`, `Argus 4`, `Cadmus-Minmus`, `Vigilance 1`, **`Ares 1`**.

## What Was Built, Fixed & Learned This Session (`3dd8cc2` → current)
1. **10 New CKAN Mods Installed & Audited (`MODS.md` updated to `66` user-selected, `37` deps; `0` MM errors/warnings):**
   - `FelineUtilityRovers`, `HeatControl`, `KerbalAtomics` (pure `LH2` NTRs; hybrid `900s LH2 / 600s LF` `LV-N`; no `NFE` integration), `MarkIVSpaceplaneSystem`, `ModularLaunchPads`, `ParkingBrake`, `SmartStage` (auto-off), `SpaceXLegs` (KRE), `TrackingStationEvolved`, `Trajectories` (bonus: **`KRPC.Trajectories v0.8.0.0`** auto-activated for live kRPC drag-compensated impact predictions!).
   - Updated `tools/export_mods.py` categories, rebuilt `tools/parts.py` cache (`1,341` parts across `151` nodes), added `KSC Extended` (post-L3 KSC expansion) to `ROADMAP.md`.
2. **Save, Subassembly & Science Hygiene:**
   - Disabled `Snacks` `loseFundsWhenHuntry = False`; cleared all `59` old debris (`97 → 31` pre-Ares); confirmed `Hestia 1`'s `PPD-F412M` + `Coriolis` run a true `1:1` closed-loop SSPXr `SoilRecycler` biosphere (`12+` Soil/day throughput with both running).
   - Fixed `Subassemblies/Atlas 2 Booster` (`fairingSize2` root, `Iguanodon` in Stage 1, `3,676 m/s @ 27 t`) and swapped `Athena 2` to retractable enclosed `2× SP-10L` solar panels.
   - Spent `2,755` sci unlocking **10 new tech nodes** (`47 → 57/151`): `Aviation`, `Aerodynamic Systems`, `Supersonic Flight`, `High Altitude Flight`, `Hypersonic Flight` (`Mk2`, `Whiplash`, `Valkyrie`), `Advanced Aerodynamics` (`Delta Wings`, `Elevon 1–5`, `A.I.R.B.R.A.K.E.S`, `KRE Grid Fin S`), `Unmanned Tech` (`RC-001S`, `RC-XS1`), `Automation` (`MK2 Drone Core`), `Nuclear Propulsion` (`LV-N`, `NV-10 'Eel'`), and `Heavy Landing` (`LY-60/99`, `KRE` large legs, `LT-POD`).
3. **FSW Upgrades & `Ares 1` Duna Lessons (`fsw/`, `tools/`, `ksp-reference`):**
   - Added `interplanetary_transfer_to()` (`OperationInterplanetaryTransfer` w/ non-fatal `"Warning:"` guard) in `fsw/maneuver.py` & `fsw/craft.py`.
   - Upgraded `craft.activate_engines(*, stage=None, part_name=None)` for stage-safe arming (never ignites upper-stage engines inside interstages!).
   - Promoted `arm_parachutes(part_name=...)` in `fsw/reentry.py` & `fsw/craft.py` (pre-arming `RC.stack` before `capsule_sep` while `HG-55` is live survives Kerbin far-side blackout).
   - **Fixed `fsw/ascent.py` off-Kerbin antenna bug:** `settings.auto_deploy_antennas` now only activates on `Kerbin` or crewed vessels (`vessel.crew_count > 0`) so MechJeb never retracts an uncrewed off-Kerbin probe's dish on liftoff and locks throttle at `0%` CommNet!
   - Fixed `KeyError: 'decoupler_enabled'` in `tools/inspect_craft.py --parts`.
   - Recorded `Experiment Storage Unit` (`0.625 m` top → `1.25 m` bottom), Duna `< 400 m/s` chute arming rule, and upfront optional-science automation policy in `.agents/skills/ksp-reference/SKILL.md`.
4. **`Ares 1` Duna Mission Completed & Reported ([reports/ares_1.md](reports/ares_1.md)):**
   - First OOPS interplanetary arrival, `75 km` LDO capture, blind volumetric dust-storm propulsive landing on bare `Spark` nozzle (`89.7°` vertical, `0.00 m/s`), and farewell transmission of all `25` Duna experiments (`+$1.46M` net funds, **`+587.3` net sci → `702.4` banked**, `+42.5` rep).

## Next Session Plan
1. **`Hestia 1` `SSOneYear` Crew Return (`+$90k`, `+3` sci):** Bring `Podrod`, `Rodbree`, `Sivey`, and `Doodry` home from `Hestia 1` — either via `Athena 2` (using our new **Daylight KSC-Targeted Landing** logic with `KRPC.Trajectories`!) or our first **`Daedalus` Mk2 Spaceplane/SSTO**!
2. **`Orion` — Crewed Minmus Program (Apollo-style LOR):** Accept `MinmusOrbit` + KARA `Explore Minmus (Crew)` (`Jeb`, `Val`, `Bill`, `Bob` free at KSC); build separate `Athena`-class CSM + dedicated 2-stage Minmus LEM (`~1,500–2,500+` Minmus science → unlocks `R.A.P.I.E.R.`, `Mark IV`, `RC-L01`/`RC-M001` inline LV RGUs, and Minmus ISRU for crewed Duna!).
3. **Daylight KSC-Targeted Landings & `Daedalus` Spaceplanes / SSTOs:** Leverage newly activated **`KRPC.Trajectories v0.8.0.0`** for pinpoint KSC capsule landings, reusable boosters (`KRE`), and `Mk2` (`Whiplash` + `MK2 Drone Core`) SSTOs for cheap `Hestia 1` resupply.
4. **Duna Follow-Up (Later):** Either mount a nuclear `AGU Jr.` Claw rescue of `Ares 1` in solar orbit or launch **`Ares 2`** on the next Duna window to close out KARA `Explore Duna (Probe)` `Return Home` (`+$1.22M`), plus revisit `KSC Extended` once KSC buildings reach Level 3.
