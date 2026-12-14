# OOPS Session Handoff

## Career State
- **Save rules:** Hardcore — `No Reverts`, `enableGroundStations = False` (**KSC L3 `250G` DSN** + Iris relays), `requireSignalForControl = True`, `plasmaBlackout = True`. (`Snacks` `loseFundsWhenHuntry = False` verified; `canStarveToDeath = False`.)
- **KSC Facilities:** Runway / Tracking Station / Launch Pad / R&D / Mission Control / Astronaut Complex Level 3; VAB / SPH Level 2 (`255` parts).
- **Resources (`persistent.sfs`):** **`$2,923,809` funds** (after `MinmusOrbit` + `Explore Minmus (Crew)` advances) | **`822.4` science** (`57/151` tech nodes unlocked; `Hestia 1` `PMA-4 'Nature'` holds `48.7` Data = `~244` sci still cooking -> **`~1,066.4` sci total**; `Aerospace Tech` `1,000` + `Heavy Aerodynamics` `300` + `Experimental Aerodynamics` `550` = `1,850` sci for full `Mk3` + `Big-S` + `R.A.P.I.E.R.`/`S.C.I.M.I.T.A.R.` stack) | **`737.0` rep** | `72` vessels (`7` Debris).
- **Roster (`12` Kerbals):**
  - **At KSC (`8` Available):** `Jeb` (Pilot), `Val` (Pilot), `Bill` (Engineer), `Bob` (Scientist), `Munbro` (Pilot), `Lagergee` (Engineer), `Leested` (Scientist), `Jouki` (Scientist). *(OG 4 free for Apollo-style `Orion` Minmus program.)*
  - **On `Hestia 1` (`4` Assigned — `SSOneYear` 1-year timer DONE):** `Podrod` (Pilot), `Rodbree` (Engineer), `Sivey` + `Doodry` (`2/2` Scientists in `PMA-4 'Nature'` lab).
- **Active contracts (`4`):**
  - **`First Crewed Orbit of Minmus`** (`+$90k` adv / `+$90k` comp / `+15` sci) — `Orion 1` closes this completely.
  - **KARA `Explore Minmus (Crew)`** (`+$750k` adv; `Crew >= 2`, `Fly By Minmus`, `Land on Minmus`, `Return Home`) — `Orion 1` tests full stack (`>= 2` crew in `Athena 2`, uncrewed `Phoebe 1` test landing); `Orion 2` (`Bob` + `Bill` in `Phoebe 1`) finishes crewed landing + return.
  - **`Live for One Year in Space` (`SSOneYear`):** `[OK]` 1-year stay completed; bring `Podrod`, `Rodbree`, `Sivey`, `Doodry` home to Kerbin to close (`+$90k`, `+3` sci).
  - **KARA `Explore Duna (Probe)`:** `[OK]` `Fly By Duna`, `[OK]` `Land on Duna`, remaining: **`Return Home`** (`+$1,218,750`, `+38` sci — open for future Claw rescue of `Ares 1` in solar orbit OR `Ares 2`).
- **Notable Offered Contracts:** `MinmusOrbit`, KARA `Explore Minmus (Crew)`, `MoonLandingStay`, `SSCrewRotation`, `FlybyEve`, `Explore Eve (Probe)`, `Explore Duna (Crew)`.
- **In Orbit / Deep Space:**
  - **`Hestia 1`** (`151.1 × 145.5 km`, `0.1°`): `3,534/4,320` LF | `4,283/5,280` Ox | `2,217/2,605` MP | `10,300/10,300` EC | `2,063/6,400` Snacks | `583/2,100` Soil (`100%` closed-loop `1:1` SSPXr `SoilRecycler` biosphere) | `48.7` Lab Data | `4` crew + parked `3`-seat `Mk1-3` lifeboat (`Poodle` safed) + `Pollux 1` tug (`Terrier` safed).
  - **`Ares 1`** (`ESCAPING` Duna -> solar orbit): `0 m/s`, `1,500/1,500` EC, `200/200` Ablator, `RC.stack` packed, all `25` Duna experiments transmitted, `Landed on Duna` stamp intact.
  - **`Argus 4`** (`230.9 × 230.2 km`, `84.0°` polar, `744 m/s` rem): Kerbin SCANsat mapper.
  - **Minmus:** `Iris-Minmus 1/2/3` (`400 km` equilateral `RA-2`), `Argus-Minmus` (`46.5 km` polar SCANsat), `Vigilance 1` (operational rover on Lesser Flats).
  - **Mun:** `Iris-Mun 1/2/3` (`800 km` equilateral `RA-2`), `Iris-Mun Mapper` (`100 km` polar SCANsat), `Selene 6 Rover` (Highlands), `Artemis 2` Landing Site (Lowlands, Breaking Ground 6-unit station + flag).
- **Completed & Archived (`missions/archive/`):** `Castor 0–8`, `Pollux 1`, `Hestia 1`, `Hestia Crew 1`, `Hestia Exp 1–4`, `Hestia Refit 1`, `Hestia Depot 1`, `Pollux Tug Depot`, `Artemis 1–2`, `Hestia Hab 1`, `Hestia Supply 1`, `Athena FT-1`, `Athena FT-2`, `Hermes 2`, `Hermes 3`, `Iris-Mun`, `Selene 6`, `Argus 4`, `Cadmus-Minmus`, `Vigilance 1`, `Ares 1`, `Daedalus 1`, **`Daedalus 2`**.

## What Was Built, Fixed & Verified This Session (`0725b5a` -> current)
1. **FSW V4 & V4.1 (`fsw/recorder.py`, `fsw/aircraft.py`, `fsw/ascent.py`, `fsw/craft.py`, `fsw/mission.py`, `fsw/science.py`):**
   - **1 Hz Flight-Data Recorder (`fsw/recorder.py`):** Automatic `1 Hz` sim-time JSONL v1 recording (`logs/flights/<mission>_<timestamp>.jsonl`, skipped on `--dry-run`) for both aircraft and rockets (`meta`, `sample`, and categorized `behavior` vs `biome` `event` pins). `fsw/ascent.py` hooks are purely passive with zero changes to MechJeb ascent logic.
   - **Reference-Frame Fix (Hardcore Pre-Flight Audit catch):** Separated horizon attitude (`v.flight()` / `surface_reference_frame`) from body-frame velocity (`v.flight(body.reference_frame)`) across `fsw/aircraft.py` and `fsw/recorder.py` (fixing `±75–83°` phantom pitch).
   - **Risk-Tiered `AeroWarpGovernor`:** `4x` calm high straight cruise (`AGL >= 1,500 m`), `3x` high steady climbs/descents, `2x` high gentle turns & stabilized outer glideslope (`> 2.5 km`, `> 200 m` AGL, excluding MechJeb `"initial"` procedure turns), `1x` for `< 1,000 m` AGL, `20 s` lookahead, gear deploy window, `< 2.5 km` final/flare/touchdown, and instant `<= 0.15 s` `T`/SAS takeover; protected by 2-hit sim-time oscillation self-ratchet (`4x -> 3x -> 2x -> 1x`). Added live `ETA` logs, optional `biome_needs_stop`, `ground_roll_smart_ass` flag (default `False` for light jets), and tuned `island_09` (`lon -73.60`, `1,150 m`) + `ksc_09` (`lon -76.00`, `1,050 m`, straight-in Grasslands gate for western returns & eastbound SSTO reentries).
2. **Craft Studio V4 & V4.1 (`tools/studio_server.py`, `studio/src/**`, `mc.py`):**
   - Added `/api/flights` & `/api/flight/<id>` (azimuthal-equidistant ENU projection, Kerbin runways/pads with `visited` + `default_visible` flags, retroactive `behavior` vs `biome` event classification).
   - Built **Flight Replay (`F`)** mode: Tacview-style 3D ribbon + ground curtain, 3° glideslope cones, Phase/Speed/Warp coloring, oriented 3D craft playback (`1x–60x`), 3 synced SVG telemetry charts (Aircraft & Rocket layouts), **Biomes (debug)** toggle (OFF by default), individual **Landmarks** dropdown toggles, 8-pass screen-space label de-overlapping with leader lines, and `[FLT]` deep-links in `mc.py`.
3. **`Daedalus 2` Western Continental Survey Completed (`missions/archive/daedalus_2.py`):**
   - Reused `SPH/Daedalus 1` (with main `LY-35` brakes dialed to `65%`): `~290 km` loop (`KSC 09` -> `5,800 m` over `Grasslands` / `Highlands` / western `Mountains` -> `WP_SOUTH_HIGHLANDS` -> open-ocean step-down -> instant `0 s` `ksc_27` alignment -> pitch-black night IFR autoland on `KSC Runway 27` at `47.7 m/s`, `-0.4 m/s` VS, `9 s` zero-wobble rollout).
   - Burned only `87.4 / 560` LF (`472.6` LF left -> `~1,800 km` high-cruise range), `$70` net flight cost (`100%` recovery), **`+44.8` sci (`822.4` banked)**, recorded `logs/flights/daedalus_2_20261214_091841.jsonl` (`1,824` samples).

## Next Session Plan
1. **`Orion 1` — Apollo 10 Style Crewed Minmus Orbit + Uncrewed `Phoebe 1` LOR Test (READY FOR SCRIPTS & LAUNCH):**
   - **Vehicles built & verified in VAB:**
     - **`VAB/Phoebe 1`** (reusable 2-stage `Mk2 Lander Can` lander, `45` parts, `9.58 t` wet, `$44,248`, `OKTO2` + `20 kNm` RW + `1,550 EC` + `40 MP` + `DTS-M1` + `2× ScienceBox` in `Mk2` side slots; `1,329 m/s` Descent `Terrier` + `1,089 m/s` Ascent `Spark`/`FL-TX220`, pad separation & crew ladder clearance verified; reference draft `docs/blueprints/phoebe_1.json`).
     - **`VAB/Orion 1`** (`121` parts, `273.6 t` wet, `$199,732`, `Kronos 1` S1 `1.53` SL TWR `2,326 m/s` + S2 `1.06` Vac TWR `2,436 m/s` = `4,762 m/s` vac -> `~1,360 m/s` spare in LKO for full Minmus TMI; `Athena 2` mounted above `Phoebe 1` on single `AE-FF3` interstage node with `1.23 m` clear gap above `Phoebe 1`'s `Clamp-O-Tron`). **Pre-launch VAB check:** Re-Root (`4`) `Orion 1` onto `Athena 2`'s `Mk3B 'Pandora'` pod (`command-25-1`), ensure `>= 2` crew in `Athena 2` and `0` crew in `Phoebe 1`.
   - **Mission profile (multi-script single-vessel per `AGENTS.md` Rule 4; pass `Artemis 1` commit + `missions/archive/artemis_1.py` directly to `Mission Author` subagent):**
     1. Launch `Orion 1` on `Kronos 1` to `100 km` LKO (`ascent.py` records 3D rocket flight into Craft Studio V4, drops `AE-FF3` fairing at `55 km` & `LES` at `60 km`), then `Kronos 1` S2 (`S-IVB`) flies plane match + Minmus TMI.
     2. Post-TMI **Transposition & Docking** (`Athena 2` Stage 6 `TD-25` -> flip `180°` -> dock nose-to-nose with `Phoebe 1` -> Stage 5 `EP-25` extracts `Phoebe 1` -> `Kronos 1` S2 child script trims onto Minmus impact for zero debris).
     3. `Athena 2 + Phoebe 1` captures into **`85°` polar Minmus orbit**: sweep **all 9 biomes `GRAVMAX`** in Space Low (`20 km`) and Space High (`45 km`, `~800–935` sci).
     4. Undock **uncrewed `Phoebe 1`** (`OKTO2`), execute autonomous Minmus landing (`Terrier`), collect surface science (`SC-9001R`, `Goo`, `GRAVMAX`, `Seismic`, `Thermometer` into `2× ScienceBox`), stage Ascent (`EP-18` + `Spark`), liftoff & LOR rendezvous/dock back to `Athena 2`, transfer science (`Collect All`), undock `Phoebe 1` Ascent Stage onto Minmus impact (zero debris).
     5. `Athena 2` (`~2,100 m/s` remaining) returns **propulsively to `Hestia 1` (`150 km` LKO)** to drop off duplicate `ScienceBox #2` into `PMA-4 'Nature'` `5×` lab, then deorbits for Kerbin RealChute splashdown (`~1,050–1,250+` sci -> unlocks full `1,850` sci `R.A.P.I.E.R.`/`S.C.I.M.I.T.A.R.` + `Mk3` + `Big-S` stack right after `Orion 1`).
2. **`Orion 2` — Crewed Minmus Landing (`Bob` + `Bill` in `Phoebe 1`):**
   - Repeat proven `Orion 1` stack with `Bob` + `Bill` landing in `Phoebe 1` (1–2 biome hops + Breaking Ground gear) to close KARA `Explore Minmus (Crew)`.
3. **First `Daedalus` Orbital SSTO (`Mk3`/`Mk2` + `Big-S` + `S.C.I.M.I.T.A.R.`) & `Hestia 1` `SSOneYear` Crew Return (`+$90k`, `+3` sci):**
   - Design in Craft Studio Wind Tunnel, dock with `Hestia 1`, bring `Podrod`, `Rodbree`, `Sivey`, and `Doodry` home, and prove `KRPC.Trajectories` eastbound `ksc_09` runway reentry.
