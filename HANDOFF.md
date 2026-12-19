# OOPS Session Handoff

## Career State
- **Save rules:** Hardcore — `No Reverts`, `enableGroundStations = False` (**KSC L3 `250G` DSN** + `Iris-Deep` `3× 169.4G` ring + `Iris-Duna` `3× 100G` ring + local Iris relays), `requireSignalForControl = True`, `plasmaBlackout = True`.
  - **Verified `SnacksProperties` (`persistent.sfs`):** `snacksPerMeal = 1`, `mealsPerDay = 3`, `enableRandomSnacking = True`, `enableRecyclers = True`, **`recyclerEfficiency2 = 40`** (**`40%` `Soil -> Snacks`, NOT `100%` closed-loop!**), `processorEfficiency = 100`, `backroundECUsage = True`, `loseFundsWhenHuntry = False`, `canStarveToDeath = False`.
- **Engine & Mod State (`2026-12-19`):** **KSP Retooled `1.13.0.11134` (Unity 6.7)** with `-popupwindow -force-d3d12`, **FSR 4.1.2 Balanced** (`RX 9070 XT`), Scatterer TAA/SMAA disabled (`68` CKAN mods in `MODS.md`).
  - **Local `GameData/OOPS_Patches/`:** `ScienceJr_Dark.cfg` + **`Snacks_ReStock.cfg`** (matte ReStock-grade `ISS Logistics` default + `HTV Cargo` `ModulePartVariants` on `snackTin500/1500/4500` & `radialSnackTin` swapped 1:1 onto ReStock's `1,684`-tri `restock-fueltank-rcs-radial-2.mu`; endcap UV concentric circles & outer flange bolts fixed and verified in `scratch/snacks_concepts/preview_3d_endcaps.png` — activates on next KSP restart, 100% active-vessel safe).
  - Pre-Retooled backup: `/home/schau/ksp_backups/oops_pre_retooled_2026-12-16.tar.gz`.
- **Live Career Telemetry (`Y22 D258 04:00`):** **`$3,491,316` funds** | **`622.3` sci** (`70/145` nodes — unlocked `exoticAlloys` `1,000` sci for `AE-FF4` `5.0 m` fairing; `+42.1` sci passive from `Ionographer`) | **`815.0` rep** | `Hestia 1` (`4` crew, **`988.2` Lab Data** / `~4,941` sci cooking) | All `8` available crew healthy (`Jeb`, `Bill`, `Bob`, `Val`, `Sivey`, `Podrod`, `Doodry`, `Rodbree`).
- **KSC Facilities:** **ALL Level 3** (VAB & SPH unlimited parts; `KSC Enhanced 2.0.0`).
- **Active Contracts (`3`):**
  - **KARA `Explore Duna (Probe)`:** remaining **`Return Home`** (`+$1,218,750`, `+38` sci — requires `VesselIsType = Probe` + `HasCrewCapacity = 0`, zero `RELAY` antennas).
  - **`Land on Duna` (`0/1`):** `+$150,000` comp, `+12` sci, `+31` rep (deadline None).
  - **`Land a rover on Duna` (`0/1`):** deadline None.
- **In Orbit / Deep Space:**
  - **LKO (`110.3 × 110.1 km`, `0.09°`) — New `3.75 m` Propellant & Supply Depot (`~142 t`, launched on `Titan 1 FT-1`):** `6,480` LF / `7,920` Ox (`S3-14400`), `13,500` LCH4 / `4,500` Ox (`S3-7200`, cooling ON), `108,000` LH2 (`2× H375-72`, cooling ON), `1,650` MP (`FL-S1`), `4,500` Snacks (`S-4500`), `15,000` EC (`RC-XL001` + `Z-10K`), `2× Gigantor XL`, `2× 16-S`, `1× Clamp-O-Tron Sr.` + `4× Clamp-O-Tron` (`PPD-MULT`).
  - **`Hestia 1`** (`150.9 × 144.9 km`, `0.09°`): `3,196/4,320` LF | `3,935/5,280` Ox | `2,141/2,605` MP | `10,300` EC | **`636.5/6,400` Snacks** | **`1,230.2/2,100` Soil** | **`988.2` Lab Data (`~4,941` sci queued)** + `1.2` stored | `4` crew (`Leested`, `Jouki`, `Lagergee`, `Munbro`). **ATTENTION:** Both `SoilRecycler`s are ON, yet `Snacks` is slowly draining and `Soil` is rising — see Snacks Investigation item below.
  - **Ike — `Argus Duna`:** `320.2 × 319.8 km @ 87.00°` polar Ike, `~99.5%` SCANsat + `M700` complete, `502 m/s` remaining.
  - **Duna — `Iris Duna 1 / 2 / 3`:** `3×` single-`RA-100` (`100G`) equilateral ring at `5,000.1 × 5,000.0 km` (`762 m/s` LFO + `7.1 MP` spare each; `158,114 km` range to `16-S`).
  - **Mun — `Sisyphus 1` + `Ast. MPJ-627`:** `58.0 × 57.5 km` (`0.06°`), `38.55 t`, `292 m/s` remaining.
  - **`Iris Deep 1 / 2 / 3`:** `3×` dual-`RA-100` + `RA-2` (`169.4G`) at `8,005 km` equatorial.
  - **`Ares 1`** (solar orbit): `0 m/s`, `Landed on Duna` stamp intact.
  - **`Argus 4`** (`230.9 × 230.2 km`, `84.0°` polar Kerbin).
  - **Minmus:** `Iris-Minmus 1/2/3`, `Argus-Minmus`, `Vigilance 1`, `Orion 1/2` descent stages & BG station (`Grand Slam` seismometer has **`+81.2` sci** remaining; `Ionographer PD-22` is `0%` done on Minmus).
  - **Mun:** `Iris-Mun 1/2/3` (`800 km`), `Iris-Mun Mapper` (`100 km`), `Selene 6 Rover`, `Artemis 2` BG seismic station, `Artemis 3` RTG `Ionographer PD-22` (`Midland Craters`), `Artemis 3` `Phoebe 3` descent stage (`East Farside Crater`).
- **Completed & Archived (`missions/archive/`):** `Castor 0–8`, `Pollux 1`, `Hestia 1`, `Hestia Crew 1`, `Hestia Exp 1–5`, `Hestia Refit 1`, `Hestia Depot 1`, `Pollux Tug Depot`, `Artemis 1–3`, `Hestia Hab 1`, `Hestia Supply 1`, `Athena FT-1/2`, `Hermes 2–4`, `Iris-Mun`, `Selene 6`, `Argus 4`, `Cadmus-Minmus`, `Vigilance 1`, `Ares 1–2`, `Daedalus 1–2`, `Orion 1–2`, `Helios FT-1`, `Iris-Deep`, `Sisyphus 1`, `Argus Duna Ike`, `Phoebe 3 FT-1/2`, **`Titan 1 FT-1`** (`titan_1_ft_1.py`).

---

## What Was Built, Flown & Decided This Session (`2026-12-19`)

### 1. `Titan 1` (`5 m` All-Hydrolox Heavy Lifter) Flight-Qualified (`missions/archive/titan_1_ft_1.py`)
- Designed in Craft Studio ([titan_1.json](file:///home/schau/code/ksp/docs/blueprints/titan_1.json)), physically `.mu`-audited (`NR-U3 (Six)` + `7× CR-2 'Vesuvius'` `1,610 kN / 425 s` S2; `NR-L2` + `4× CR-9B 'Fuji'` `Compact` @ `35%` gimbal + `2× S2-33 'Clydesdale'` S1; `8×` RealChutes patched directly into `Titan 1.craft`), and fixed `tools/inspect_craft.py` to apply KSP `.craft` `modMass` (correcting `~37 t` B9 `LH2/O` dry-mass overcount).
- **Verified LKO Rating:** **`150 t` operational / `165 t` hard cap** (`3,836 m/s` Vac @ `150 t`, SL `1.33`, Core Sep `1.21 Vac`, S2 `0.72 Vac` after `2,768 m/s` S1 -> `0` blockers / `0` warnings). Naming line locked: `Hyperion 1` (`4 t`) -> `Atlas 1/2` (`6/27 t`) -> `Kronos 1` (`57 t`) -> **`Titan 1` (`150 t`, `5 m`)** -> future **`Zeus 1` (`7.5 m`)**.
- **FT-1 Flight Result:** Lifted our **`~142 t` `3.75 m` LKO Propellant & Supply Depot** (`3×` prior heaviest payload, `735.8 t` pad) into `110.3 × 110.1 km` (`0.09°`), released Depot with 100% full tanks, deorbited solo `Titan 1 S2` off KSC East Coast, and recovered **`+$59,775`** (`$58,975` splashdown + `$800` clamps; `~$177k` net launch cost).
- **FT-1 lessons captured in `ksp-reference` & `titan_1_ft_1.py`:**
  1. Rotate `Clydesdale` SRBs `90°` (North/South on pad) when saving final `Titan 1 Booster` subassembly so no pad roll is needed for eastward `90°` pitchover.
  2. Always disable payload decoupler crossfeed (`TD-37` was ON in FT-1, caught live).
  3. Keep `airbrake1` stowed (`brakes = False`) through peak heating (`uncasedTemp = 1,200 K` deployed vs `2,400 K` stowed — 2 deployed brakes burned off on FT-1).
  4. Automated excess-fuel burnoff (`> 320 m/s` -> `~220 m/s` reserve via symmetric MechJeb plane-change out-and-back) is already implemented in `missions/archive/titan_1_ft_1.py` for future `Titan 1` scripts.
  5. Shut down `7× Vesuvius` after `s2_deorbit` before chute descent so stray throttle inputs cannot fire S2 under drogues.

### 2. ReStock-Grade `Snacks` Overhaul (`GameData/OOPS_Patches/Snacks_ReStock.cfg`)
- Replaced flat `Alpha = 255` stock textures with matte (`Alpha median 40`) `2048×2048` inline and `1024×1024` radial textures + `*_NRM.png` normal maps in two selectable VAB `ModulePartVariants` themes (**`ISS Logistics`** default + **`HTV Cargo`**), and swapped `radialSnackTin` 1:1 onto ReStock's `1,684`-tri `restock-fueltank-rcs-radial-2.mu`.
- Fixed operator-reported top/bottom bulkhead circle stepping & 3/9 o'clock outer-flange bleed (`build_snacks_textures.py` calibrated exact dome pie-wedge radius `318.55 px` and exact flange UV triangles; verified in `scratch/snacks_concepts/preview_3d_endcaps.png` — activates on next KSP restart).

### 3. `Hestia 1` Snacks / `SoilRecycler` Investigation (CRITICAL BEFORE MOTHERSHIP DESIGN)
- `Hestia 1` dropped to **`636.5/6,400` Snacks** while **`Soil` climbed to `1,230.2/2,100`** even with **both `SoilRecycler`s turned ON**.
- Ground-truth `persistent.sfs` revealed **`recyclerEfficiency2 = 40`** (default Snacks setting: only `40%` of Soil recycles into Snacks -> `1.8` net Snacks/Kerbal-day, `1.67×` stretch, **not** `100%` closed-loop!), and `SSPXR-Snacks.cfg` sets `Soil` input ratio = `0.00004630/s` (`1.0` Soil/day base) + `3.0 EC/s` under `backroundECUsage = True`.
- **Action needed next session:** Inspect `SnacksUtils` C# / GitHub source (or decompiled/config behavior) to understand:
  1. Exact `SoilRecycler` throughput formula (why `Soil` piled up to `1,230.2` with both recyclers ON — `RecyclerCapacity` scaling, `ScienceSkill` specialist bonus, or background EC/warp catchup throttling),
  2. Why **EVA Snacks behavior glitches after timewarp**,
  3. Exact Snacks + Soil + Recycler sizing needed for an **8-crew, `~1,000`-day Duna round-trip** (at `40%` efficiency: `8 × 1,000 × 1.8 = 14,400` net Snacks -> `4× S-4500` = `18,000` Snacks / `19.8 t` wet, or `~11,500` net if `R4NCH-3R`'s `1.3×` boost applies -> verify in Snacks code!).
  - *Immediate `Hestia 1` status:* Still has `~53–89` Kerbin days left at `636.5` Snacks; our new `110 km` LKO Depot already has `4,500` Snacks sitting right below `Hestia 1` for an easy resupply whenever needed.

### 4. Locked Interplanetary & Fleet Roadmap (Zero Unproven Parts on Crewed Duna)
Operator policy: **No crew flies to Duna until `Orion 3`, both Duna probe/rover contracts (`Ares 3/4`), and uncrewed nuclear/cryo/reentry flight tests are 100% proven.**

- **R&D Shopping List (Full Audit in `scratch/rd_audit_y22.md`):**
  - Already unlocked (`70/145`): `exoticAlloys` (`AE-FF4` `5.0 m` fairing), full stock + Lynx ISRU, full `2.5 m` SSPXr habs (`Coriolis`, `PPD-F412M`, `PPD-20`), `0.625–3.75 m` CryoEngines/CryoTanks (`H375-72`), `5 m` LFO/Cryo tanks & mounts, `PB-NUK-III`, `RA-100`/`88-88`/`RFL-100`, medium radiators.
  - **Remaining Duna/Mothership R&D (`2,700–3,700` sci — easily covered by `Hestia 1`'s `~4,941` sci + `Orion 3`'s `~2,900+` sci):**
    - `improvedNuclearPropulsion` (`550`) + `advNuclearPropulsion` (`1,000`) -> **`NV-500 'Poseidon'`** (`2.5 m`, `310 kN`, `925 s` vac, trimodal EC)
    - `nuclearPower` (`300`) + `largeNuclearPower` (`550`) -> **`MX-1 'Garnet'`** (`0.55 t`, `200 EC/s`) & **`MX-1B 'Prometheus'`** (`1.68 t`, `625 EC/s`) for eclipse-proof LH2 cryocooling & hydroponics
    - `scienceTech` (`300`) -> `M4435 Narrow-Band Scanner`, `SPRT Medium Scanning Arm`, `SCAN-R2` (for `Ares 4` Duna Rover)
    - Optional: `specializedFuelStorage` (`1,000`) for large `H375-144` / `H500` LH2 tanks + `EP-50`
  - **Later Post-Duna R&D (`Helios 2` Mk4 Heavy Cargo SSTO for `Hestia 2`):** `aerospaceComposites` (`1,000`) + `expAircraftEngines` (`1,500`) -> `30–60 t` reusable `2.5 m`-bay shuttle (`Helios 2`) to build/service `Hestia 2` alongside `Titan 1`.
  - **Traps to skip:** `longTermHabitation` (`1,000` — KPBS only, does NOT gate 3.75 m centrifuges), `advOffworldMining` (`1,500` — ISRU already unlocked), `highPowerElectricalSystems` (`2,250`), and empty CTT nodes (`recycling`, `specializedScienceTech`, `longTermScienceTech`, `offworldManufacturing`, `microwavePowerTransmission`, `colossalRocketry`, `resourceExploitation`).

- **Locked Crewed Duna + Ike Architecture (NASA DRA 5.0 Style):**
  - **`2.5 m` Compact Closed-Loop Nuclear Mothership (`Option 1B + 2A`):** Uses already-unlocked `Coriolis` centrifuge + `PPD-F412M` hydroponics (`0` hab sci!) + `NV-500 'Poseidon'` (`925 s` LH2 NTR) + `MX-1 'Garnet'` fission reactor + `SystemHeat` medium radiators.
  - **Non-capturing Mothership + Single Multi-Crew Return Pod:** Saves `~1,000 m/s` (total Mothership Δv `~2,900–3,000 m/s` -> only `~25–35 t` LH2!). On Kerbin approach (`Pe 35 km`), crew transfers into **one** rigid heat-shielded reentry assembly (avoiding KSP's `23 km` physics-range deletion of simultaneous dual pods), undocks, and lets the Mothership burn up cleanly behind them. **Target crew manifest:** Unite Orion + Artemis (**`8` crew**) if Snacks + single `8`-seat reentry stack (tested uncrewed at `3,800 m/s` first!) verify clean.
  - **Single Reusable 3-Seat Duna + Ike Lander (`~11–12 t` wet):** Pilot + Engineer (repacks RealChutes) + Scientist (resets 1× Goo/SciJr). `Mk2 Lander Can` (`1.51 t`) + `Mk1 Lander Can` (`0.66 t`) + `2× Terrier` (`~2,050 m/s` single stage, `~3.2` Duna SL TWR) + radial RealChutes; lands on Duna (`~200 m/s` retro + `~1,500 m/s` ascent), docks back to Mothership, refuels from a small `~7.5 t` LFO tank, and flies a second sortie to **Ike** (`~900 m/s` round-trip). *(Note: `Phoebe 3` is also rated for every body in Stock + OPM except **Tylo, Slate, Laythe, and Eve**.)*

---

## Next Session Plan (Ordered Priority)
1. **Quick Housekeeping & Diagnostics (10 min):**
   - Restart KSP to verify the fixed `Snacks` endcap alignment in VAB + on `Hestia 1` / LKO Depot; rotate `Titan 1`'s `Clydesdale` SRBs `90°` North/South and save **`Titan 1 Booster`** subassembly (`150 t` rated / `165 t` cap).
   - Audit **`Snacks` C# / background `SoilRecycler` & EVA warp behavior** to resolve `Hestia 1`'s rising `Soil` (`1,230.2`) / draining `Snacks` (`636.5`) and lock true interplanetary Snacks math.
2. **Mission #1 — `Orion 3` (Crewed 7-Biome Minmus Grand Tour, closes out 100% of Minmus, `~2,830–3,030` direct sci + `+81.2` seismic + `Ionographer`):**
   - **Stage 1 Recon already DONE.** Operator builds lighter **`Athena 3`** (`12.0–16.5 t` pad wet for unstretched `Kronos 1`, `>= 2,550–2,750 m/s` solo Vac, `Mk1-3` + `OKTO2` + `Cheetah`/`Poodle`, `2× ScienceBox` above heat shield, `Crossfeed Disabled` on nose `Clamp-O-Tron`, `Abort Group (LES): OK`).
   - **3 quick `Phoebe 3` VAB tweaks:** (1) Enable **Crossfeed on `EP-18`** (`EnginePlate1p5`) with Descent tank priority `10` > Ascent `0` (zero manual fuel transfers across all 7 biomes!), (2) add **`1× Communotron 16-S`** on Ascent Stage (`Antenna=NO` fixed), (3) pack 4-part Breaking Ground **`Ionographer PD-22`** RTG kit (`0.16 t`) in `CargoStorageUnit`.
   - Run `tools/survey_body.py --body Minmus --fetch --render` -> Stage 3 `Mission Author` (`orion_3.py`, `orion_3_phoebe.py`, `orion_3_s2_disposal.py`, `45 km` `85°` polar LOR, 7 biomes: `Lesser Flats -> Great Flats -> Highlands -> Slopes -> Greater Flats -> Midlands -> Poles`) -> Stage 4 `Pre-Flight Auditor` -> fly!
3. **Mission #2 & #3 — `Ares 3` & `Ares 4` (Duna Window `Y22 D355`, `~97` days out from `Y22 D258`):**
   - **`Ares 3` (Uncrewed Duna Sample Return):** Closes KARA `Explore Duna (Probe)` (`+$1.22M`, `+38` sci) + `Land on Duna` (`+$150k`) while proving Duna entry, subsonic RealChute/retro landing, Duna ascent, Duna->Kerbin transfer, and `3,800 m/s` Kerbin reentry uncrewed.
   - **`Ares 4` (Uncrewed Duna Rover + Narrow-Band Scanner):** Closes `Land a rover on Duna` and scouts flat, boulder-free crewed landing zones + ore.
4. **Mission #4 — Uncrewed Nuclear / Cryo / `3,800 m/s` Reentry Flight Test (`Titan 1`):**
   - Proves `Poseidon` NTR + `MX-1 'Garnet'` reactor + `SystemHeat` + CryoTanks LH2 cooling + uncrewed `3,800 m/s` multi-crew reentry pod before committing 8 Kerbals to the Duna + Ike Mothership on the next window.
5. **Optional Side Quests:** Real-life `Artemis II` (`SLS Block 1 + Orion`, blueprint ready at [artemis_2_sls.json](file:///home/schau/code/ksp/docs/blueprints/artemis_2_sls.json)); later **`Helios 2` Mk4 Heavy Cargo SSTO** + **`Hestia 2`**.
