# OOPS Session Handoff

## Career State
- **Save rules:** Hardcore — `No Reverts`, `enableGroundStations = False` (**KSC L3 `250G` DSN** + `Iris-Deep` `3× 169.4G` ring + `Iris-Duna` `3× 100G` ring + local Iris relays), `requireSignalForControl = True`, `plasmaBlackout = True`. (`Snacks` `loseFundsWhenHuntry = False` verified; `canStarveToDeath = False`.)
- **Engine & Mod State (`2026-12-18`):** **KSP Retooled `1.13.0.11134` (Unity 6.7)** with `-popupwindow -force-d3d12`, **FSR 4.1.2 Balanced** (`RX 9070 XT`), Scatterer TAA/SMAA disabled (`68` CKAN mods in `MODS.md`). Added local ReStock Dark variant for 1.25 m inline `SC-9001 Science Jr.` in `GameData/OOPS_Patches/ScienceJr_Dark.cfg` + `Textures/restock-materialbay-125-dark.png` (matching `FL-T200 Dark`, interior bay `Mat[1..5]` untouched). Pre-Retooled backup at `/home/schau/ksp_backups/oops_pre_retooled_2026-12-16.tar.gz`.
- **Live / Cached Career Telemetry (`Y22 D223 04:19`):** **`$4,368,724` funds** | **`400.5` sci** (`+56.5` sci total from `FT-1` + `FT-2` Mun impacts; `69/145` nodes) | **`816.8` rep** | `Hestia 1` (`4` crew, `100%` closed-loop Snacks, `136.2` Lab Data / `~681` sci cooked).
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
- **Completed & Archived (`missions/archive/`):** `Castor 0–8`, `Pollux 1`, `Hestia 1`, `Hestia Crew 1`, `Hestia Exp 1–5`, `Hestia Refit 1`, `Hestia Depot 1`, `Pollux Tug Depot`, `Artemis 1–2`, `Hestia Hab 1`, `Hestia Supply 1`, `Athena FT-1`, `Athena FT-2`, `Hermes 2`, `Hermes 3`, `Iris-Mun`, `Selene 6`, `Argus 4`, `Cadmus-Minmus`, `Vigilance 1`, `Ares 1`, `Daedalus 1`, `Daedalus 2`, `Orion 1`, `Helios FT-1`, `Orion 2`, `Iris-Deep`, `Sisyphus 1`, `Ares 2`, `Argus Duna Ike`, **`Phoebe 3 FT-1`** (`phoebe_3_ft1.py`), **`Phoebe 3 FT-2`** (`phoebe_3_ft2.py`).

## What Was Built, Flown & Audited This Session (`2026-12-18`)
1. **Mun Planetary Survey (`docs/maps/mun_*`):** Ran `tools/survey_body.py --fetch --render --body Mun`. Top multi-biome hubs: `H4` (`-10.90°, -168.10°`, `Midlands`, `4` biomes in `20 km`), `H5` (`+10.90°, -86.90°`, `Lowlands`, `3` biomes in `10 km` + `Highlands` `35 km`), `H3` (`-13.40°, +155.30°`, `Midlands`, `42 km` east of `Artemis 2`), `H1` (`-19.10°, +51.60°`, flattest `4.12° / 7.63°`).
2. **Custom Airless Suborbital Hopper FSW (`fsw/hopper.py` + `fsw/landing.py` + `fsw/craft.py`):**
   - Explicitly approved under `AGENTS.md` Rule 2: Battin depressed/lofted Lambert boost, 20-point great-circle ridge-peak clearance, rotating-sphere RK4 impact predictor (KSP left-handed spin), ridge-safe `COAST` warp, CoM-to-footpad compensation, and calm-touchdown Apollo ZEM/ZEV PDG (`25 m` hover flare, `0.72` braking sizing, verified `10/10` PASS in `scratch/sim_hopper.py` + interactive viewer `scratch/hopper_sim_viewer.html`).
   - `fsw/landing.py`: auto-deploys `RestockRigidLegs` (`LTR-*`) via `v.control.gear = True` at `< 250 m` radar during MechJeb landings + optional `stage_on_liftoff=True` simultaneous Stage 0 decouple + ignition (zero sloped-terrain dwell).
   - Locked **stable-orbit manual booster/carrier separation** into `AGENTS.md` Rule 4 & `ksp-reference` Fact 12.
3. **Dark `Science Jr.` ReStock Patch (`GameData/OOPS_Patches/ScienceJr_Dark.cfg`):** ReStock `FL-T200 Dark`-matched `ModulePartVariants` (`White` / `Dark`) for inline `science_module`, preserving interior bay (`Mat[1..5]`) and blue caution stripes.
4. **`Phoebe 3` Fully Flight-Qualified Across `FT-1` & `FT-2` (`missions/archive/phoebe_3_ft{1,2}.py`):**
   - `Phoebe 3A` (`22.17 t` uncrewed, `2× Terrier` Descent `2,029 m/s`, `1× Terrier` Ascent `1,835 m/s` on slim `1.875 m` Orion/ESM-style trunk, `4×` Dark `SC-9001` pods, `4× rcsblock-aero-5way-1`, `1× RC.stack` `36 m` dual Nylon chute in Stage `0` for future Duna chute-hopping, `LTR-1` rigid legs).
   - **`Phoebe 3 FT-2` Verified Results (`+26.8` sci BG seismic, `0` debris):**
     - Stable-orbit manual `Kronos S2` separation handoff (`45.1 × 44.8 km` Mun) + `LTR-1` auto-gear deploy on MechJeb landing.
     - `Hop #1 (10 km)`: **`315 m/s` (`1.25x`), `2.0 m` miss, `0.53 m/s` touchdown**.
     - `Hop #2 (25 km, +284 m, 9.2° slope)`: **`452 m/s` (`1.15x`), `5.2 m` miss, `0.60 m/s` exact touchdown** (down from `2.15 m/s` on `FT-1`).
     - Dynamic Ascent-to-Descent LFO cross-transfer triggered cleanly before `Hop #3`; operator took manual control on Hop #3 terminal descent to sidestep a `ParallaxContinued` solid boulder cleanly.
     - Simultaneous `stage_on_liftoff=True` Fire-in-the-Hole Ascent (`Stage 2 -> 1`, `RC.stack` safe at `0`) -> `20.2 × 19.9 km` Mun orbit with **`582 m/s` spare** even after lending fuel to Descent.
     - **2-axis `4× rcsblock-aero-5way-1` RCS test:** axial (fwd) **`+0.28 m/s` (`0.00°` drift, `0.16 MP`)** | lateral (right) **`+0.59 m/s` (`0.08°` drift, `0.41 MP`)** -> **100% qualified for LOR docking**.
5. **Real-Life NASA SLS Block 1 + Orion (`Artemis II`) Blueprint (`docs/blueprints/artemis_2_sls.json`):** `64` parts, `37.56 m` tall, `206.95 t` pad wet, `$82,933`, `100%` unlocked, `48/48` `.mu` meshes (`0` fallbacks, `0` blockers) — Orange `LH2/LOX` Core (`4× CR-2 'Vesuvius'`) + `2× Pollux` SRBs + hollow LVSA/`LH2/LOX` ICPS (`CE-60 'Pavonis'`) + slim `1.875 m` Orion ESM (canted X-wing solar) + `Mk1-3` Orion CM (`SDHI_ParaDock`, `BPC`, `LES`). Ready in Craft Studio (`/studio`).

## Next Session Plan
1. **Quick Pre-`Artemis 3` Polish (`~5 min`):**
   - Add configurable `hover_alt_m: float = 25.0` to `fsw/hopper.py` / `craft.hop_to(...)` so crewed `Artemis 3` can pass **`hover_alt_m=75.0`** (Apollo "High Gate" — kills horizontal speed at `75 m` AGL for a `~15–20 s` straight-down `ParallaxContinued` boulder inspection window for only `~20–25 m/s`).
   - Update `Phoebe 3` subassembly in VAB with `FT-2`'s verified upgrades (`4× rcsblock-aero-5way-1`, `RC.stack` in Stage 0, `SurfAntenna`, `OKTO2`, `ROOT: mk1-3pod`).
2. **Priority #1 — Crewed `Artemis 3` (Mun Apollo J-Mission 4-Biome Hopper LOR + `Hestia 1` Stopover):**
   - Stack **`Athena 2/3` (`~23.7 t`) + `Phoebe 3A` (`~22.2 t`) = `~45.9 t`** onto a stretched **`Kronos 1B` / `Kronos 2`** (add **`+1× S3-7200` LF/Ox to S1** -> keeps `S1 SL TWR ~1.28`, `S2 Vac TWR 0.95`, gives `~1,200 m/s` LKO spare for 100% Mun TLI + `~350 m/s` S2 daylight BG seismic impact on `Artemis 2` `-12.96°S, +143.04°E`).
   - Follow standard 5-stage pipeline (`missions/artemis_3.py` + `missions/artemis_3_phoebe.py` + optional `artemis_3_s2_disposal.py`), including:
     - Stable-orbit manual separation handoffs (Rule 4).
     - `4` untouched Mun biomes (`H4` or `H5`) with `hover_alt_m=75.0`, dynamic Ascent-to-Descent LFO cross-transfer *and* reverse excess-Descent-to-Ascent top-off before FITH liftoff so zero fuel is wasted.
     - `2×` surface science sets (Set 1 -> `Hestia 1` Lab on return + optional `~681` sci transmit & crew rotation; Set 2 -> daylight KSC splashdown).
3. **Optional Side Quest — Fly Real-Life `Artemis II` (`SLS Block 1 + Orion`):** Build from [artemis_2_sls.json](file:///home/schau/code/ksp/docs/blueprints/artemis_2_sls.json) in VAB for a crewed HEO checkout -> ICPS prox-ops -> Mun free-return flyby -> skip-entry splashdown.
4. **Priority #2 (Parked, Ready Anytime) — `Ares 3` Mini-Gateway (`Y22 D355` Duna window)** & Follow-On **Crewed `Ares 4` Duna Gateway + `Phoebe 3A` Duna Chute-Hopper**.
