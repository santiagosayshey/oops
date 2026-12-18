# OOPS Session Handoff

## Career State
- **Save rules:** Hardcore — `No Reverts`, `enableGroundStations = False` (**KSC L3 `250G` DSN** + `Iris-Deep` `3× 169.4G` ring + `Iris-Duna` `3× 100G` ring + local Iris relays), `requireSignalForControl = True`, `plasmaBlackout = True`. (`Snacks` `loseFundsWhenHuntry = False` verified; `canStarveToDeath = False`.)
- **Engine & Mod State (`2026-12-18`):** **KSP Retooled `1.13.0.11134` (Unity 6.7)** with `-popupwindow -force-d3d12`, **FSR 4.1.2 Balanced** (`RX 9070 XT`), Scatterer TAA/SMAA disabled (`68` CKAN mods in `MODS.md`). Added local ReStock Dark variant for 1.25 m inline `SC-9001 Science Jr.` in `GameData/OOPS_Patches/ScienceJr_Dark.cfg` + `Textures/restock-materialbay-125-dark.png` (matching `FL-T200 Dark`, interior bay `Mat[1..5]` untouched). Pre-Retooled backup at `/home/schau/ksp_backups/oops_pre_retooled_2026-12-16.tar.gz`.
- **Live / Cached Career Telemetry (`Y22 D222 01:42`):** **`$4,528,624` funds** | **`373.7` sci** (`+29.7` sci from `Phoebe 3 FT-1` Mun impacts; `69/145` nodes) | **`816.8` rep** | `Hestia 1` (`4` crew, `100%` closed-loop Snacks, `136.2` Lab Data / `~681` sci cooked).
- **KSC Facilities:** **ALL Level 3** (VAB & SPH unlimited parts; `KSC Enhanced 2.0.0`).
- **Active contracts (`3`):**
  - **KARA `Explore Duna (Probe)` (`3–4/5`):** remaining **`Return Home`** (`+$1,218,750`, `+38` sci — requires `VesselIsType = Probe` + `HasCrewCapacity = 0`, zero `RELAY` antennas).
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
  - **Mun:** `Iris-Mun 1/2/3` (`800 km`), `Iris-Mun Mapper` (`100 km`), `Selene 6 Rover`, `Artemis 2` BG seismic station (`-12.959°S, +143.039°E`, solar-powered — `~36.8 / 168.0` sci collected after `FT-1` impacts, **`~131` sci still available** via daylight S-IVB impact).
- **Completed & Archived (`missions/archive/`):** `Castor 0–8`, `Pollux 1`, `Hestia 1`, `Hestia Crew 1`, `Hestia Exp 1–5`, `Hestia Refit 1`, `Hestia Depot 1`, `Pollux Tug Depot`, `Artemis 1–2`, `Hestia Hab 1`, `Hestia Supply 1`, `Athena FT-1`, `Athena FT-2`, `Hermes 2`, `Hermes 3`, `Iris-Mun`, `Selene 6`, `Argus 4`, `Cadmus-Minmus`, `Vigilance 1`, `Ares 1`, `Daedalus 1`, `Daedalus 2`, `Orion 1`, `Helios FT-1`, `Orion 2`, `Iris-Deep`, `Sisyphus 1`, `Ares 2`, `Argus Duna Ike`, **`Phoebe 3 FT-1`** (`phoebe_3_ft1.py`).

## What Was Built, Flown & Audited This Session (`2026-12-18`)
1. **Mun Planetary Survey (`docs/maps/mun_*`):** Ran `tools/survey_body.py --fetch --render --body Mun`. Top multi-biome hubs: `H4` (`-10.90°, -168.10°`, `Midlands`, `4` biomes in `20 km`), `H5` (`+10.90°, -86.90°`, `Lowlands`, `3` biomes in `10 km` + `Highlands` `35 km`), `H3` (`-13.40°, +155.30°`, `Midlands`, `42 km` east of `Artemis 2`), `H1` (`-19.10°, +51.60°`, flattest `4.12° / 7.63°`).
2. **Custom Airless Suborbital Hopper FSW (`fsw/hopper.py` + `craft.hop_to(...)`):**
   - Explicitly approved under `AGENTS.md` Rule 2: Battin depressed/lofted Lambert boost optimizer, 20-point great-circle ridge-peak elevation sampling, rotating-sphere RK4 impact predictor (KSP left-handed spin `omega_vec = (0, -rotational_speed, 0)`), ridge-safe `COAST` rails warp, CoM-to-footpad compensation, and Apollo ZEM/ZEV optimal powered descent + vertical terminal flare via kRPC `AutoPilot` (with `Mission.disarm_all()` teardown).
   - Post-`FT-1` calm-touchdown upgrade verified **`10/10` PASS** in `scratch/sim_hopper.py` (including Scenario 10 `Mun 25 km +284 m, 9.2° slope, 3.0 m CoM-foot`: `476.1 m/s`, `2.49 m` miss, `0.60 m/s` vertical, `0.00 m/s` horizontal, `26.5 m` pre-terminal clearance); interactive 10-scenario HTML viewer exported to `scratch/hopper_sim_viewer.html`.
   - Also upgraded `fsw/landing.py`: auto-triggers `v.control.gear = True` at `< 250 m` radar during MechJeb landings (`RestockRigidLegs` `LTR-*` fix) and added optional `stage_on_liftoff: bool = False` (simultaneous Stage 0 decouple + ignition, zero sloped-terrain dwell).
3. **`Phoebe 3` Architecture, Dark `Science Jr.` Patch & `Phoebe 3 FT-1` Uncrewed Mun Qual (`missions/archive/phoebe_3_ft1.py`):**
   - Pivoted from rover to Duna-ceiling universal `Mk1-3` hopper (`docs/blueprints/phoebe_3.json` reference + operator's `52`-part `21.93 t` VAB `Phoebe 3` subassembly with quad Dark `SC-9001` pods, `2× Terrier` Descent `2,067 m/s`, `1× Terrier` Ascent `1,933 m/s` on slim `1.875 m` `FL-TX440/220` trunk).
   - Authored and installed ReStock-matched Dark `SC-9001 Science Jr.` texture + `ModulePartVariants` patch (`GameData/OOPS_Patches/ScienceJr_Dark.cfg` + `Textures/restock-materialbay-125-dark.png`).
   - Flew **`Phoebe 3 FT-1`** (`0` aborts, `0` debris, `7` WebP photos, `+29.7` sci on `Artemis 2` BG seismic):
     - `Hop #1 (10 km)`: **`297 m/s` (`1.18x`), `1.3 m` miss, `0.39 m/s` touchdown**.
     - `Hop #2 (25 km, +284 m, 9.2° slope)`: **`436 m/s` (`1.11x`), `3.4 m` miss** (last-second `2.15 m/s` catch -> fixed in calm `25 m` `fsw/hopper.py` upgrade).
     - `Ascent Stage`: **`674 m/s`** to `20.1 × 20.0 km` Mun orbit (**`1,369 m/s` spare**), committed to `-10 km` Mun impact.
     - **Critical catch:** `Mk1-3` built-in RCS smoke test measured `0.00 MP` / `-0.01 m/s` on `control.forward = 0.5` — **zero axial forward translation nozzles** -> must add **`4× RV-105`** on `FL-TX440` before crewed LOR!
4. **Workspace Rule Update (`AGENTS.md` Rule 4 & `ksp-reference` Fact 12):** Locked in **stable-orbit manual booster/carrier separation** (no suborbital tug-drop; always park in stable orbit and pause at `wait_for_player` for manual decouple + separate booster deorbit).

## Next Session Plan
1. **Priority #1 — `Phoebe 3A` (`FT-2` Uncrewed Qual Flight):**
   - Operator upgrades `Phoebe 3` subassembly in VAB: add **`4× RV-105` RCS** on `FL-TX440` (mandatory for LOR docking), **`1× RC.stack` RealChute** (`1.25 m` inline ring chute under `dockingPort1`, sized for `22 t` Duna @ `15–20 m/s`, `Spare Chutes >= 5`, staging disabled) for Duna chute-assisted hopping, and optional fuel bump if desired.
   - Fly a fast uncrewed **`Phoebe 3A FT-2`** qual flight verifying:
     1. Calm-touchdown `fsw/hopper.py` (`25 m` hover flare -> `0.6 m/s` on sloped craters) + `fsw/landing.py` `LTR-1` auto-gear deploy.
     2. Stable-orbit manual `Kronos S2` separation (`wait_for_player` handoff -> optional daylight `S2` BG seismic impact on `Artemis 2` `-12.96°S, +143.04°E`).
     3. Dynamic Ascent-to-Descent spare LFO transfer checkpoint (`wait_for_player` when `descent_dv < next_hop` and `ascent_dv - body_floor > 300 m/s`) enabling `3–4` hops on Mun.
     4. Simultaneous `stage_on_liftoff=True` Ascent liftoff + `4× RV-105` 6-axis RCS translation verification!
2. **Priority #2 — Crewed `Artemis 3` (Mun Apollo J-Mission 4-Biome Hopper LOR + `Hestia 1` Stopover):**
   - Stack **`Athena 2/3` (`~23.7 t`) + `Phoebe 3A` (`~22.2 t`) = `~45.9 t`** onto a stretched **`Kronos 1B` / `Kronos 2`** (add **`+1× S3-7200` LF/Ox to S1** -> keeps `S1 SL TWR ~1.28`, `S2 Vac TWR 0.95`, gives `~1,200 m/s` LKO spare for 100% Mun TLI + `~350 m/s` S2 BG seismic impact!).
   - Harvest `2×` science sets across `4` untouched Mun biomes (`H4` or `H5`), dock `Athena` at `Hestia 1` (load Set 1 into Lab, optional transmit `~681` cooked sci + crew rotation), then daylight KSC splashdown.
3. **Priority #3 (Parked, Ready Anytime) — `Ares 3` Mini-Gateway (`Y22 D355` Duna window)** & Follow-On **Crewed `Ares 4` Duna Gateway + `Phoebe 3A` Duna Chute-Hopper**.
