# OOPS Session Handoff

## Career State
- **Save rules:** Hardcore — `No Reverts`, `enableGroundStations = False` (**KSC L3 `250G` DSN** + `Iris-Deep` `3× 169.4G` ring + `Iris-Duna` `3× 100G` ring + local Iris relays), `requireSignalForControl = True`, `plasmaBlackout = True`. (`Snacks` `loseFundsWhenHuntry = False` verified; `canStarveToDeath = False`.)
- **Engine & Mod State (`2026-12-18`):** **KSP Retooled `1.13.0.11134` (Unity 6.7)** with `-popupwindow -force-d3d12`, **FSR 4.1.2 Balanced** (`RX 9070 XT`), Scatterer TAA/SMAA disabled. Removed `OPTSpacePlaneMain` & `OPTReconfig` in CKAN (`68` user-selected CKAN mods in `MODS.md`; `compatible_ksp_versions.json` at `1.13.0`). Pre-Retooled backup at `/home/schau/ksp_backups/oops_pre_retooled_2026-12-16.tar.gz`.
- **Live / Cached Career Telemetry (`Y22 D220`):** **`$4,687,615` funds** | **`344.0` sci** (`69/145` nodes — bought **`Composites`** `-300` sci for `Clamp-O-Tron Sr.` & `PPD-MULT`) | **`816.8` rep** | `Hestia 1` (`4` crew, `100%` closed-loop Snacks, `136.2` Lab Data / `~681` sci cooked).
- **KSC Facilities:** **ALL Level 3** (VAB & SPH unlimited parts; `KSC Enhanced 2.0.0`).
- **Active contracts (`3`):**
  - **KARA `Explore Duna (Probe)` (`4/5`):** remaining **`Return Home`** (`+$1,218,750`, `+38` sci — requires `VesselIsType = Probe` + `HasCrewCapacity = 0`, zero `RELAY` antennas; verified `VesselParameterGroup` `land` + `return` identical to `Orion 2`).
  - **`Land on Duna` (`0/1`):** `+$150,000` comp, `+12` sci, `+31` rep (deadline None).
  - **`Land a rover on Duna` (`0/1`):** deadline None.
- **In Orbit / Deep Space:**
  - **Ike — `Argus Duna` (Gen-2 Wide-FOV SCANsat Mapper):** **`320.2 × 319.8 km @ 87.00°` polar Ike**, `~99.5%` Ike SCANsat + `M700` complete (`+$1.27M` + `+269` sci total Ike payout), **`502 m/s` remaining**, `15,540 EC`, `89%` sig, all 7 scanners active.
  - **Duna — `Iris Duna 1 / 2 / 3` (Duna Deep-Space Relay Ring):** `3×` single-`RA-100` (`100G`, `90.7%` @ arrival / `81.9%` @ `35.4 Gm` conjunction via `Iris Deep`) equilateral ring at **`5,000.1 × 5,000.0 km`** (`0.02 s` period spread; `762 m/s` LFO + `7.1 MP` spare each; `99.90%` Duna surface + `100%` Ike 24/7 coverage; `158,114 km` range to a fixed `16-S` omni).
  - **Mun — `Sisyphus 1` + `Ast. MPJ-627`:** **`58.0 × 57.5 km` (`0.06°`, `ecc 0.0009`)**, `38.55 t`, **`292 m/s`** Poodle KER Δv remaining.
  - **`Iris Deep 1 / 2 / 3` (Kerbin Deep-Space Relay Ring):** `3×` dual-`RA-100` + `RA-2` (`169.4G`) at `8,005 km` equatorial (`27 m` SMA spread).
  - **`Hestia 1`** (`150.6 × 145.2 km`, `0.09°`): `3,196/4,320` LF | `3,935/5,280` Ox | `2,141/2,605` MP | `10,300` EC | `979.9/6,400` Snacks | `894.8/2,100` Soil (`100%` closed-loop) | `136.2` Lab Data (`~681` sci) + `1.2` stored | `4` crew (`Leested`, `Jouki`, `Lagergee`, `Munbro`).
  - **`Ares 1`** (solar orbit): `0 m/s`, `1,500` EC, `200` Ablator, `RC.stack` packed, `Landed on Duna` stamp intact.
  - **`Argus 4`** (`230.9 × 230.2 km`, `84.0°` polar): Kerbin SCANsat mapper.
  - **Minmus:** `Iris-Minmus 1/2/3` (`400 km`), `Argus-Minmus` (`46.5 km`), `Vigilance 1` rover, `Orion 1/2` descent stages & BG station.
  - **Mun:** `Iris-Mun 1/2/3` (`800 km`), `Iris-Mun Mapper` (`100 km`), `Selene 6 Rover`, `Artemis 2` BG seismic station (`7.1 / 168.0` sci collected — **`+160.9` sci still available** via S-IVB / ascent-stage impact!).
- **Completed & Archived (`missions/archive/`):** `Castor 0–8`, `Pollux 1`, `Hestia 1`, `Hestia Crew 1`, `Hestia Exp 1–5`, `Hestia Refit 1`, `Hestia Depot 1`, `Pollux Tug Depot`, `Artemis 1–2`, `Hestia Hab 1`, `Hestia Supply 1`, `Athena FT-1`, `Athena FT-2`, `Hermes 2`, `Hermes 3`, `Iris-Mun`, `Selene 6`, `Argus 4`, `Cadmus-Minmus`, `Vigilance 1`, `Ares 1`, `Daedalus 1`, `Daedalus 2`, `Orion 1`, `Helios FT-1`, `Orion 2`, `Iris-Deep`, `Sisyphus 1`, `Ares 2`, **`Argus Duna Ike`** (`argus_duna_ike.py`).

## What Was Built, Flown & Audited This Session (`2026-12-17`–`18`)
1. **`Argus Duna` Stage-2 Ike Hop (`17328fa`):** Full 5-stage pipeline for `missions/archive/argus_duna_ike.py`. Upgraded target orbit from `150` to `350/320 km @ 87°` polar Ike (100% FOV on `R-EO-1`/`SAR-X`/`VS-3`, 70% on `MS-2A`/`SCAN-RX`). Nodal `AN` prograde burn (`189.7 m/s`, zero trim) -> MCC -> Ike capture -> `87.00°` plane change -> circularized at **`320.2 × 319.8 km @ 87.00°`** (`502 m/s` spare). Completed `Flyby the Moon of Duna` + `SCAN_Significant.Ike` + `SCAN_Exceptional.Ike` + Ike map transmission = **`+$1,268,320` funds, `+269.1` sci**.
2. **Planetary Cartography Tool & Duna/Ike Landing Survey (`f13f86a`):**
   - Built reusable `tools/survey_body.py` (`--fetch` kRPC `144×69` grid + `7×7` micro-pad flatness search + `5×5` exact `surface_normal` vs `msl_normal` verification; `--render` SCANsat `1232×616` PNG compositor + `2×3` zoom contact sheet + interactive HTML atlas; `--self-test` offline).
   - Generated `docs/reports/duna_ike_landing_survey.md` + `docs/maps/{duna,ike}_{layered_atlas,candidates_zoom}.png` + `docs/maps/{duna,ike}_atlas.html`.
   - **Locked-in Duna/Ike campaign sites:** `Duna H1` (`0.90°S, 19.10°W`, `Midland Sea`, `388 m`, `96%` air, `3.90°/7.05°`, `3` biomes in `25 km`) reserved for Rover & Crewed `Ares 4`; `Duna P4` (`6.60°N, 89.70°E`, `Lowlands`, `560 m`, `94%` air, `4.28°/7.48°`) for `Ares 3` proving; `Ike P2` (`8.40°S, 79.10°W`, `Lowlands`, `1.93°/3.73°`) + `Ike H2` (`9.10°S, 51.90°W`, `Central Mountain Range`, `1.99°/4.73°`).
   - Removed `OPTSpacePlaneMain` & `OPTReconfig` in CKAN and regenerated `MODS.md`.
3. **RealChute `OOPS Duna` Presets & Offline Craft Validator (`b9429c2`):**
   - Added `OOPS Duna Radial Drogue` (Kevlar, `2×`, `9/4.5 km`, `12 m`, `mustGoDown = True`) and `OOPS Duna Radial Main` (Nylon, `4×`, `5/1.8 km`, `40 m`, `mustGoDown = True`) to `GameData/RealChute/Plugins/PluginData/Presets.cfg`.
   - Added automatic `RealChuteModule` audit (`mustGoDown`, Duna thin-air guards) to `tools/inspect_craft.py`.
4. **`Ares 3` Mini-Gateway Recon & Stage 2 Blueprints — PARKED CLEANLY (`b9429c2`):**
   - Unlocked `Composites` (`-300` sci). Completed Stage 1 Recon (`Explore Duna (Probe)` GUID/zero-relay rules, transfer window `Y22 D360–D392` -> arrival `Y23 D265–D282` -> return `Y24 D374–D385`).
   - Authored & verified (`0` `.mu` fallbacks) all 4 Craft Studio 3D blueprints (`~32.6 t` total on `Kronos 1` vs `57 t` cap): `docs/blueprints/ares_3_hub.json`, `ares_3_return_pod.json`, `phoebe_duna_p.json`, `phoebe_ike_p.json`.
   - *(Note: partial VAB draft `VAB/Ares 3 Return Pod.craft` was saved with 2 pending fixes when picked back up: add `RC.stack` parachute above capsule + tuck `4× ScienceBox` inside `2× Service Bay (1.25m)` for `HeatShield1` thermal shadow; `DTS-M1` `5G` confirmed sufficient instead of `HG-55`.)*

## Next Session Plan
1. **Priority #1 — `Artemis 3` (Crewed Mun Apollo J-Mission LOR + Separate Rover + `Hestia 1` Stopover):**
   - **Step 0 — Mun Planetary Survey:** Run `.venv/bin/python tools/survey_body.py --fetch --render --body Mun` (live kRPC once KSP is open; Mun `720×360` SCANsat PNGs already exist in `GameData/SCANsat/PluginData/`, or export `1232×616` Rectangular for extra crispness) to find a flat **`~4–5`-biome equatorial junction** on the Mun. (`16/17` Mun biomes are still untouched for crewed `surfaceSample`/`evaReport`/`crewReport`, and `12–15/17` untouched for `Gravioli`/`Seismic`/`Temp`/`Baro`/`Materials`/`Goo`.)
   - **Step 1 — Updated `Phoebe` + Separate Rover Architecture (`Kronos 1` `57 t` LKO cap):**
     - Keep proven **`Athena 2`** (`Mk1-3` CSM) mostly unchanged.
     - Upgrade **`Phoebe 3`** (2-stage Mun LOR lander) to carry a **separate lightweight crewed Munar Rover** (`~0.5–1.0 t`, `EAS-1` seat(s) + wheels + `OKTO2` + `ScienceBox` + science) slung cleanly underneath `Phoebe 3`'s Descent Stage belly (between radial descent engines -> dropped straight onto its wheels via `TD-06` after touchdown, zero CoM offset — direct Apollo 15–17 LRV / Artemis LTV precedence; also evaluate rolling-descent-stage option if preferred, though operator prefers a separate rover).
     - Carry `2×` surface science sets (Set 1 -> **`Hestia 1`** Lab, Set 2 -> Kerbin recovery) + slam spent S-IVB and/or `Phoebe 3` Ascent Stage into the Mun to harvest `Artemis 2`'s remaining **`+160.9` sci** Breaking Ground seismic sensor!
   - **Step 2 — `Hestia 1` Stopover & KSC Return:** `Athena 3` returns from Mun to `150 km` LKO, docks to `Hestia 1` (load Set 1 Mun science into Lab, optionally transmit `~681` cooked sci & rotate crew), then undocks for daylight `KRPC.Trajectories` KSC splashdown.
   - Follow standard **5-stage mission pipeline** (`Recon` -> `Craft Blueprint` for `Phoebe 3` + Munar Rover -> `Mission Author` -> `Pre-Flight Auditor` -> `Rollout Briefing`).
2. **Priority #2 (Parked, Ready Anytime) — Resume `Ares 3` Mini-Gateway:**
   - All 4 blueprints (`docs/blueprints/ares_3_*.json`, `phoebe_*_p.json`) and `OOPS Duna` RealChute presets are ready. Finish `Ares 3 Return Pod` VAB fixes (`RC.stack` + `2× Service Bay`) + build `Phoebe Duna P`, `Phoebe Ike P`, `Mini-Hub + Capture Stage` onto `Kronos 1`, warp at KSC to `~Y22 D355` (zero S2 cryo boiloff), and fly `ares_3_carrier.py` -> `phoebe_duna_p.py` -> `phoebe_ike_p.py` -> `ares_3_return.py`.
3. **Priority #3 (Follow-On) — Crewed `Ares 4` Duna Gateway Station & Duna Science Rover:**
   - Duna Science Rover -> `Duna H1` (`0.90°S, 19.10°W`, `Midland Sea` / `Midland Canyon` / `Lowlands` `25 km` ring).
   - Crewed `Ares 4` Duna Lab Station (consider unlocking `Nuclear Power` `300 sci` for `MX-0 'Toaster'` `60 EC/s` fission reactor + radiators to power Lab + closed-loop Snacks in Duna's `43%` sunlight), docking inline onto `Ares 3` `Mini-Hub`'s `2.5 m Clamp-O-Tron Sr.` port.
