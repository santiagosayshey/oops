# OOPS Session Handoff

## Career State
- **Save rules:** Hardcore — `No Reverts`, `enableGroundStations = False` (KSC L2 50G + Iris relays), `requireSignalForControl = True`, `plasmaBlackout = True`.
- **Resources (`persistent.sfs`):** `1,425,715` funds | **`2,786.5` science** (`47/145` nodes unlocked; `Hestia 1` `PMA-4 'Nature'` still holds `76.4` Data = `~382` sci slow-cooking → `~3,169` sci total) | `692.0` rep | `97` vessels (`59` Debris — clear in Tracking Station!).
- **Roster (`12` Kerbals):**
  - **At KSC (`8` Available):** `Jeb` (Pilot), `Val` (Pilot), `Bill` (Engineer), `Bob` (Scientist), `Munbro` (Pilot), `Lagergee` (Engineer), `Leested` (Scientist), `Jouki` (Scientist). *(OG 4 free for Apollo-style `Orion` Minmus.)*
  - **On `Hestia 1` (`4` Assigned, `SSOneYear` 1-year stay ticking):** `Podrod` (Pilot, `PMA-2`), `Rodbree` (Engineer, `PMA-2`), `Sivey` + `Doodry` (`2/2` Scientists in `PMA-4 'Nature'` lab).
- **Active contracts (`3`):**
  - **`Live for One Year in Space` (`SSOneYear`):** `[OK]` new crew delivered to `Hestia 1`; 1-year stay / final crew return (`+$90k`, `+3` sci).
  - **Duna Probe (`2`, no deadline):** `FlybyDuna` (`+$300k`, `+25` sci) + KARA `Explore Duna (Probe)` (flyby, land, return).
- **In Orbit (Equatorial LKO):**
  - **`Hestia 1`** (`151.1 × 145.5 km`, `0.1°`): `3,534/4,320` LF | `4,283/5,280` Ox | `2,217/2,605` MP | `7,934/10,300` EC | `2,527/6,400` Snacks | `120/2,100` Soil | `76.4` Lab Data | `4` relief crew + parked `3`-seat `Mk1-3` lifeboat (`Poodle` safed) + `Pollux 1` tug (`Terrier` safed).
  - **`Argus 4`** (`230.9 × 230.2 km`, `84.0°` polar, `744 m/s` rem): Kerbin SCANsat mapper (all `5` Kerbin SCANsat contracts done).
- **In Orbit / Surface (Minmus & Mun):**
  - **Minmus:** `Iris-Minmus 1/2/3` (`400 km` equilateral `RA-2` relay ring), `Argus-Minmus` (`46.5 km` polar SCANsat mapper), `Vigilance 1` (operational 6-wheel rover on Lesser Flats).
  - **Mun:** `Iris-Mun 1/2/3` (`800 km` equilateral `RA-2` relay ring), `Iris-Mun Mapper` (`100 km` polar SCANsat), `Selene 6 Rover` (Highlands), `Artemis 2` Landing Site (Lowlands, Breaking Ground 6-unit station + flag).
- **Completed & Archived (`missions/archive/`):** `Castor 0–8`, `Pollux 1`, `Hestia 1`, `Hestia Crew 1`, `Hestia Exp 1–4`, `Hestia Refit 1`, `Hestia Depot 1`, `Pollux Tug Depot`, `Artemis 1–2`, `Hestia Hab 1`, `Hestia Supply 1`, `Athena FT-1`, `Athena FT-2`, `Hermes 2`, `Hermes 3`, `Iris-Mun`, `Selene 6`, `Argus 4`, `Cadmus-Minmus`, `Vigilance 1`.

## What Was Built, Fixed & Learned This Session (`8f4e7e6` → current)
1. **`RealChute` FSW Support & Flight Qualification (`Athena FT-1`, `Athena FT-2`, `Hestia Exp 4`):**
   - `fsw/reentry.py` now handles both stock `ModuleParachute` and `RealChuteModule` (calls `chute.deploy()` + retry loop, avoids `CheckStock()` crash, resets state across drogue-cut → main-deploy, `3x` warp above `2,850 m` drogue and `4x` once `-vspd < 15 m/s`). Verified `4.7 m/s` (`FT-2`) and `5.6 m/s` (`Hestia Exp 4`) hands-off landings with `Athena 1.25m Combo` preset.
2. **Mission Control Flavour Pack (`fsw/log.py`, `fsw/photo.py`, `fsw/ascent.py`):**
   - Custom 10-event polyphonic audio jingle pack (`assets/sounds/*.wav`, chosen via `tools/jingle_showcase.py`).
   - Automated HUD-free `mission.screenshot()` / `craft.screenshot()` (`sc.ui_visible` + `sc.screenshot` → post-mission lossless WebP archiving in `screenshots/<run_id>/`).
   - Smooth `20 Hz` monotonic pad hold-down throttle ramp (`10% → 100%` over `~1.4 s` + `0.25 s` thrust check = **`~10–15 m/s`** pad Δv) and automatic `60 km` suborbital LES jettison (`les_alt_km=60.0`).
3. **Hard LV Payload Ratings & `Atlas 2 Booster` (`AGENTS.md`, `ksp-reference`, `tools/inspect_craft.py`):**
   - `Hestia Exp 4` Attempt 1 stalled on under-rated `Atlas 1` (`0.58` S2 Vac TWR). Codified exact Gen-2 LKO caps (`Hyperion 1 <= 4.0 t`, `Atlas 1 <= 6.0 t`, `Atlas 2 <= 27.0 t`, `Kronos 1 <= 57.0 t`), elevated `S2 Vac TWR < 0.85` (when `S1 Δv < 2,400 m/s`) to a hard `CRITICAL BLOCKER` (`exit=1`) in `tools/inspect_craft.py`, and built **`Atlas 2 Booster`** (`MR-4 'Iguanodon'` `1,000 kN` S2).
4. **`Hestia Exp 4` Phasing/Δv Debrief & FSW Safety Fixes (`3516494`, `adbf369`):**
   - Stacking `0DSLM` (`6.9 Mm`, `15.7°`) + `Hestia 1` on `Athena 2` left only `+40 m/s` margin, and MechJeb's old `max_phasing_orbits=5` burned `~370+ m/s` across two phasing-orbit kicks (resolved via `8`-pass `50 km` aerobrake + `$22k` **`Hermes 3`** `Hyperion 1` tanker refuel).
   - **Fixes landed:** `fsw/maneuver.py` pre-burn KER total-Δv shortfall guard (aborts & returns control before ignition if `node.delta_v > total_dv + 5 m/s`); `fsw/rendezvous.py` Snacks-aware `_auto_phasing_orbits()` (`[5, 25]` clamp, `min(5% endurance, 2 Kerbin days) / T`, `25` uncrewed); `fsw/connection.py` crewed Pilot local-control bypass in `wait_for_comms()`.
   - **Root-caused `Snacks v1.29.0` EVA fine bug:** `SnacksUtils.dll` `<runProcessingBatch>d__45` re-queries `FlightGlobals.Vessels` during multi-day warp catch-up and charges newly spawned EVA Kerbals (`1`-meal pack) for pre-EVA warp time.
5. **Permanent Tooling & Pre-Tool Guard Hook (`adbf369`):**
   - Upgraded [tools/status.py](file:///home/schau/code/ksp/tools/status.py) (live active vessel orbit, per-part crew roster, KER Δv, engines, resources, `--dv-to`, `--deorbit` + offline sandboxed `--save`, `--vessel`, `--science`), added [tools/krpc_api.py](file:///home/schau/code/ksp/tools/krpc_api.py) (offline schema lookup), added `--parts`/`--list` to [tools/inspect_craft.py](file:///home/schau/code/ksp/tools/inspect_craft.py), added `Mission` validation to [tools/lint.py](file:///home/schau/code/ksp/tools/lint.py), and installed [.agents/hooks.json](file:///home/schau/code/ksp/.agents/hooks.json) + [.agents/hooks/guard_commands.py](file:///home/schau/code/ksp/.agents/hooks/guard_commands.py) to block ad-hoc `python -c` scripts and keep elevated commands single & prefix-matchable.

## Next Session Plan (Exact User-Requested Order)

### 1. Mods First (Install via CKAN, then run `.venv/bin/python tools/export_mods.py` & inspect new parts/tech nodes)
- **QoL / VAB:** `SmartStage`, `Tracking Station Evolved`
- **Launch Towers:** `AlphaMensae's Modular Launch Pads (MLP)` (KSP 2-style towers + swing arms, safe for in-progress saves & `Parallax Continued`)
- **Landing Legs & Grip:** `Kerbal Reusability Expansion (KRE)` + `Parking Brake` (optional small `OOPS_Patches` leg-friction MM patch)
- **Nertea / Nils277 gaps:** `Kerbal Atomics`, `Heat Control`, `Feline Utility Rovers` *(check new parts & tech nodes with `tools/parts.py` before spending science!)*

### 2. Save & Subassembly Hygiene (Quick)
- Disable **`Lose Funds When Hungry`** in KSP Difficulty Settings → Snacks Penalties (workaround for `Snacks v1.29.0` warp-backlog EVA fine bug).
- Terminate **`59` old Debris** objects in Tracking Station (speeds up Snacks catch-up dramatically).
- Fix `Subassemblies/Atlas 2 Booster` staging (`Iguanodon` in Stage 4, not Stage 5 with `Allosaur`) and swap `Athena 2`'s non-retractable `OX-10L` solar panels to retractable **`SP-W 3x2` / `SP-10L`**.

### 3. Spend Science (`2,786.5` Banked, `~3,169` w/ Lab — AFTER Installing Mods)
- User priorities (re-check costs after any new mod tech nodes):
  - **Minmus Ore Mining / ISRU:** `Advanced Science Tech` (`550` sci → `Convert-O-Tron 125`, `Drill-O-Matic Jr`, tanks, surface scanner) or `+ Experimental Science` (`1,550` sci → full `2.5 m` ISRU).
  - **Remote Guidance Units:** `Unmanned Tech` (`300` sci → `RC-001S` `1.25 m`, `RC-XS1`), `+ Advanced Unmanned Tech` (`850` → `RC-M001`), `+ Large Probes` (`1,550` → `RC-L01`).
  - **Spaceplanes (`Daedalus`):** `Aerodynamics` → `Supersonic` (`250` → `Mk2`) → `Hypersonic` (`1,100` → `Whiplash`) → `Aerospace Tech` (`2,100` → `CR-7 R.A.P.I.E.R.`).
  - Also consider `Heavy Landing` (`300` sci → `LT-POD` heavy lander legs, `2.5 m` base cradles).

### 4. Roadmap Discussion & Next Missions
- **Daylight KSC-Targeted Landings:** Design atmospheric deorbit/reentry targeting (daylight sun-angle + KSC longitude phasing / MechJeb Landing Guidance) for high-recovery capsules (`~95–98%`), reusable boosters, and `Daedalus` SSTOs.
- **Duna Probe (`FlybyDuna` + `Explore Duna (Probe)`):** Uncrewed probe on `Atlas 1` (`<= 6.0 t`, `~2,300 m/s` spare in LKO).
- **`Orion` Crewed Minmus Program (Apollo-style LOR):** Separate `Athena`-class CSM + dedicated 2-stage Minmus LEM (`Jeb`, `Val`, `Bill`, `Bob` free at KSC; pair with Minmus ISRU mining rig and `$1.73M+` offered Minmus surface contracts).
