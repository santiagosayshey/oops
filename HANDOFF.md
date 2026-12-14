# OOPS Session Handoff

## Career State
- **Save rules:** Hardcore — `No Reverts`, `enableGroundStations = False` (**KSC L3 `250G` DSN** + Iris relays), `requireSignalForControl = True`, `plasmaBlackout = True`. (`Snacks` `loseFundsWhenHuntry = False` verified; `canStarveToDeath = False`.)
- **KSC Facilities:** Runway / Tracking Station / Launch Pad / R&D / Mission Control / Astronaut Complex Level 3; VAB / SPH Level 2 (`255` parts).
- **Resources (`persistent.sfs`):** **`$3,109,803` funds** | **`298.0` science banked** (`60/151` tech nodes unlocked — **`Aerospace Tech`**, **`Heavy Aerodynamics`**, and **`Experimental Aerodynamics`** unlocked; `Hestia 1` `PMA-4 'Nature'` lab still holds **`393.9` Data (`~1,969` sci cooking)** + `2.3` stored) | **`766.7` rep** | `73` vessels (`8` Debris).
- **Roster (`12` Kerbals):**
  - **At KSC (`8` Available):** `Jeb` (Pilot), `Val` (Pilot), `Bill` (Engineer), `Bob` (Scientist), `Munbro` (Pilot), `Lagergee` (Engineer), `Leested` (Scientist), `Jouki` (Scientist).
  - **On `Hestia 1` (`4` Assigned — `SSOneYear` 1-year timer DONE):** `Podrod` (Pilot), `Rodbree` (Engineer), `Sivey` + `Doodry` (`2/2` Scientists cooking `393.9` Data = `~1,969` sci in `PMA-4 'Nature'` lab).
- **Active contracts (`3`):**
  - **KARA `Explore Minmus (Crew)`** (`+$750k` adv; `[OK]` Crew `>= 2`, `[OK]` `Fly By Minmus`, remaining: `Land on Minmus`, `Return Home`) — ready for **`Orion 2`** (`Bob` + `Bill` landing in proven `Phoebe 1`).
  - **`Live for One Year in Space` (`SSOneYear`):** `[OK]` 1-year stay completed; bring `Podrod`, `Rodbree`, `Sivey`, `Doodry` home to Kerbin to close (`+$90k`, `+3` sci).
  - **KARA `Explore Duna (Probe)`:** `[OK]` `Fly By Duna`, `[OK]` `Land on Duna`, remaining: **`Return Home`** (`+$1,218,750`, `+38` sci — open for future Claw rescue of `Ares 1` in solar orbit OR `Ares 2`).
- **In Orbit / Deep Space:**
  - **`Hestia 1`** (`150.8 × 145.7 km`, `0.1°`): `3,196/4,320` LF | `3,935/5,280` Ox | `2,203/2,605` MP | `10,300/10,300` EC | `2,017/6,400` Snacks | `17.6/2,100` Soil (`100%` closed-loop biosphere) | **`393.9` Lab Data (`~1,969` sci) + `2.3` stored** | `4` crew + parked `3`-seat `Mk1-3` lifeboat + `Pollux 1` tug.
  - **`Ares 1`** (`ESCAPING` Duna -> solar orbit): `0 m/s`, `1,500/1,500` EC, `200/200` Ablator, `RC.stack` packed, `Landed on Duna` stamp intact.
  - **`Argus 4`** (`230.9 × 230.2 km`, `84.0°` polar): Kerbin SCANsat mapper.
  - **Minmus:** `Iris-Minmus 1/2/3` (`400 km` equilateral `RA-2`), `Argus-Minmus` (`46.5 km` polar SCANsat), `Vigilance 1` (rover on Lesser Flats), `Orion 1` `Phoebe 1` Descent Stage monument on `Great Flats` (`+0.01, -98.49`).
  - **Mun:** `Iris-Mun 1/2/3` (`800 km` equilateral `RA-2`), `Iris-Mun Mapper` (`100 km` polar SCANsat), `Selene 6 Rover` (Highlands), `Artemis 2` Landing Site (Lowlands, Breaking Ground 6-unit station + flag).
- **Completed & Archived (`missions/archive/`):** `Castor 0–8`, `Pollux 1`, `Hestia 1`, `Hestia Crew 1`, `Hestia Exp 1–4`, `Hestia Refit 1`, `Hestia Depot 1`, `Pollux Tug Depot`, `Artemis 1–2`, `Hestia Hab 1`, `Hestia Supply 1`, `Athena FT-1`, `Athena FT-2`, `Hermes 2`, `Hermes 3`, `Iris-Mun`, `Selene 6`, `Argus 4`, `Cadmus-Minmus`, `Vigilance 1`, `Ares 1`, `Daedalus 1`, `Daedalus 2`, `Orion 1` (`orion_1.py`, `orion_1_s2_disposal.py`, `orion_1_phoebe.py`), **`Helios FT-1`** (`helios_ft_1.py`).

## What Was Built, Flown & Proven This Session (`a7d1598` -> current)
1. **OOPS Mission Control V5 (`988eb1f`, `mc/` + `Makefile` — Unified Monochrome Web Cockpit):**
   - **Backend (`mc/server/`):** FastAPI + Uvicorn + native WebSockets (`/ws/telemetry`, `/ws/runs`) running a single persistent kRPC broker (`10 Hz` pose/attitude in Flight with `trail_unchanged` delta suppression, `2 Hz` idle, scene-guarded warp reads, `persistent.sfs` offline fallback, and fixed `disarm_vessel_krpc()` including `aircraft_autopilot`/`aircraft_approach`). Concurrent multi-tab `RunManager` with `OOPS_LOG_PATH` isolated logs (`fsw/log.py` -> `logs/runs/*.log`), HTTP 409 active-vessel concurrency guard, `Continue`/`Take Control`/`Give Back`/`Abort & Safe`, and lazy-warmed Craft Studio adapter (`Cache-Control: no-cache`).
   - **Frontend (`mc/web/`):** Routed SvelteKit (`@sveltejs/adapter-static`) + Tailwind v4 + sharp monochrome `shadcn-svelte` tokens (`🌍 OOPS` `Chakra Petch` brand mark + favicon). Boots straight to **Mission Control** (`/`) with multi-tab runs, dedicated `×` tab close, `+ New Run ▾` ready/recent dropdown, AST step timeline, `INFO`/`DEBUG` log stream, pinned handover bar, separate `APOAPSIS`/`PERIAPSIS` cards (`~3.3 Hz`), and `LiveViewport3D` (`OrbitControls` + 60–144 FPS `lerp`/`slerp` interpolation).
   - **Craft Studio (`/studio`) & Flight Replay (`/flights`):** Decluttered 3D-only `.mu` viewer (`Metrics` + `Wind Tunnel` tabs, `All | Drafts | VAB | SPH` Vehicle Switcher, `Display ▾` popover, silhouette-clearing exploded callouts + Option 01 aviation schematic anchor glyphs + `Label Spread` slider, landing-gear additive `Flare` removal, real `PARTDATA` `strutConnector`/`fuelLine` endpoint rendering, wingless VAB rocket `N/A` stability fix) + Flight Replay with time/spatial event-pin clustering (`<= 25 s` / `250 m`) and synchronized 2×2 `uPlot` charts.
   - Archived legacy `mc.py` -> `tools/archive/mc_tui.py`, retired old `studio/`, updated `AGENTS.md`, `oops-delegation`, and `ksp-reference` (added `Helios` SSTO program + Vehicle vs. Mission/Sortie naming rule).
2. **`Helios 1` SR-71 Twin-Tail Orbital Crew SSTO & `Helios FT-1` Qualification ([reports/helios_ft_1.md](reports/helios_ft_1.md)):**
   - Unlocked `Aerospace Tech`, `Heavy Aerodynamics`, and `Experimental Aerodynamics` via `Hestia 1` lab transmission.
   - Designed (`docs/blueprints/helios_1.json`) and built **`SPH/Helios 1`** (`46` parts, `35.57 t` wet / `15.25 t` dry, `$66,070`, `6` seats: `Mk2 Cockpit` + `MK2 Crew Cabin` + `MK2 Drone Core`, flush dorsal `Mk2 Clamp-O-Tron`, `2× AE-2B S.C.I.M.I.T.A.R.`, `Big-S` wet delta/strakes, SR-71 `15°` inward-canted twin `Tail Fin`s, `2× Advanced Canard` fixing Retry #1 `SM +1.65 m -> +1.25 m STABLE`, `2× Fuel Cell` + `Z-1k` + `S-500` Snacks + `16-S` inside `CRG-04`).
   - Flew **`Helios FT-1`** (`0/6` crew): caught & cleared MechJeb global `Limit Q = 20 kPa` live -> **Mach `5.20`** airbreathing (`2,166 K` peak) -> simultaneous `ClosedCycle` -> **`84.8 × 84.6 km` LKO** -> **`Hestia 1` `0.22 m/s` dorsal hard dock** -> depot top-up (`360 LF / 440 Ox`) -> `KRPC.Trajectories` `Pe 42.6 km` deorbit -> `56 km` uncrewed Stock SAS `stability_assist` blackout hold (**`1,249 K` peak reentry skin**) -> `ksc_09` gate -> autonomous **`KSC Runway 09` touchdown (`57.7 m/s`, `-1.2 m/s` VS, `46/46` parts intact, `LF 222 / Ox 599` remaining, `100%` Runway recovery)**.

## Next Session Plan
1. **Quick `Helios 1` & FSW/MC V5 Polish (from `Helios FT-1` Lessons Learned):**
   - Explicitly clear MechJeb `mj.thrust_controller.limit_to_max_dynamic_pressure = False` on aircraft/SSTO launch (`fsw/aircraft.py` / Helios scripts).
   - Hold Smart A.S.S. Surface `pitch = 10°` through takeoff rotation until `AGL > 10 m` before handing to MechJeb `AircraftAutopilot` (eliminates heavy-SSTO ground-roll right drift & sluggish rotation).
   - Debounce `mc/server/runner.py` `continue_run()` so stray buffered newlines can't skip consecutive `wait_for_player` handovers, and add a short flush check in `fsw/photo.py` before archiving end-of-mission screenshots.
   - Optional `SPH/Helios 1` tweak: add `1× Advanced Inline Stabilizer` (`0.10 t`, `+15 kNm` → `33 kNm`) inside `CRG-04` for snappier vacuum slews.
2. **`Helios 1` Mission 1 — `Hestia 1` `SSOneYear` 4-Crew Return (`Podrod`, `Rodbree`, `Sivey`, `Doodry`):**
   - Launch empty (`0/6`), park at **`122 km` LKO** (`100×` KSP warp tier), dock to `Hestia 1`, board `Podrod` (`Mk2 Cockpit`, `plasmaBlackout`-immune Pilot control) + `Rodbree`, `Sivey`, `Doodry` (`MK2 Crew Cabin`), bring all 4 home to `KSC Runway 09` to close **`Live for One Year in Space`**.
3. **Station Upgrade — Dedicated `Hestia 1` Helios Docking Boom / PMA:**
   - Launch an extended high-clearance forward docking boom/PMA for `Hestia 1` (clear of solar trusses & parked craft) for routine `Helios 1` and future `Mk4` `Helios 2` dockings.
4. **`Orion 2` — Crewed Minmus Landing (`Bob` + `Bill` in `Phoebe 2` -> closes KARA `Explore Minmus (Crew)`):**
   - Park `Athena` at `45 km`, launch `Phoebe` into `20 km`, wait on surface (`<= 5.6 h`) for zero-plane-change polar window, add `Communotron 16-S` omni on `Phoebe` Ascent Stage + external Magnetometer on `Athena`.
5. **Warp Optimization Pass:**
   - Standardize LKO rendezvous parking above `120 km` (`100×` warp ceiling), review `sc.warp_to` lead times, and tune `AeroWarpGovernor` ceilings for long jet climbs/cruises.
