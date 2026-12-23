# B.A.S. — Design Philosophy, Systems Engineering & FreeIva Walkthrough

> **Blueprint:** [`bas_assembled.json`](file:///home/schau/code/ksp/docs/blueprints/bas_assembled.json) (`318` parts | `180.01 t` dry / `612.77 t` full wet | `54.0 m × 29.7 m × 70.0 m`)
> **Interface Spec:** [`spec.md`](file:///home/schau/code/ksp/docs/blueprints/bas/spec.md) (`15` standalone launchable modules | `14/14` interfaces verified to `0.0 mm`, `0` 3D SAT overlaps, `0` `.mu` fallbacks, `100%` unlocked tech @ `94/145` nodes)
> **Candidate Program Names:** **Olympus Station** · **Hestia 2 (Hestia Prime)** · **Aegis Orbital Complex** · **Hephaestus Yard** · **Hyperion Gateway**

---

## 1. Architectural Philosophy: "Quiet Front, Industrial Back, Orthogonal Wings"

Large orbital stations fail in two predictable ways: **visiting-vehicle geometry traps** (solar arrays, radiators, or centrifuges blocking high-span shuttles and deep-space tugs) and **structural/mass sprawl** (putting heavy wet tanks off-axis or forcing every lightweight module onto an oversized expendable rocket).

`B.A.S.` solves both by enforcing **three hard spatial zones along a horizontal `Z` spine** (`200 × 200 km`, `0.0°` equatorial LKO, `+Y` Zenith, `-Y` Nadir):

```text
                       ZENITH (+Y)
                            │
                [Mod 3A: Science & RA-100 Comms]       ← 2.5m Helios 2 payload
                 (MPL-LG-2, Oculus, 100G Relay)
                            │
  PORT (-X) ◄══[Mod 4P2]═[Mod 4P1]══╦══[Mod 4S1]═[Mod 4S2]══► STARBOARD (+X)
  500 EC/s Solar  1,500kW Rad       ║   1,500kW Rad   500 EC/s Solar   (54.0m span)
  (±Y blankets)   (±Z radiators)    ║   (±Z radiators) (±Y blankets)
                                    ║
     FORE (-Z: Crew & Shuttle)      ║              AFT (+Z: Heavy Propellant Depot)
  ◄─────────────────────────────────╬──────────────────────────────────────────────►
  Helios 2 Berth @ Z=-39.4m         ║  Core (Z=0)         15m 3.75m LFO Trunk     3-Way 90° Hub @ Z=+27.6m
  ├── PPD-A1 Boom + PPD-24 Lounge   ║  ├── PXL-T1 Spine   ├── 2× S3-14400 (144t)  ├── Arm A (0°/+Y):   LFO (108t)
  ├── PXL-E 'Mercury' (24.3m ring)  ║  └── PXL-10 Control └── FL-S1 (1,650 MP)    ├── Arm B (120°):    LH2/O (Odysseus)
  ├── Mod 2LP/2LS: 60k Snacks (±X)  ║                                             ├── Arm C (240°):    CH4/O + MP
  └── PXL-1 (12 crew) + R4NCH-3R    ║                                             └── Aft Tip (+Z):    3.75m Tanker Port
                                    │
                [Mod 3B: Airlock, Nadir Cupola & ERV]  ← 2.5m Helios 2 payload
                 (PPD-MULT, EVAC-U-8, PPD-12, Athena 3)
                            │
                        NADIR (-Y)
```

### Key Geometric & ISS-Derived Decisions

1. **Unobstructed `Helios 2` Fore Terminal (`Z = -39.40 m`, `-Z` facing):**
   - `SPH/Helios 2` measures `33.1 m` nose-to-tail with a `~34–37 m` wingspan and docks nose-first via `mk4nose-docking` (`nodeType = size1`).
   - Placing its dedicated `Clamp-O-Tron` at the far forward tip of the Habitation spine puts the entire `Helios 2` airframe in the empty `-Z` half-space (`Z = -39.4` to `-72.5 m`, `0` intrusions verified).
   - A `10.21 m` pressurized vestibule (`PPD-24 'Panorama'` + `PPD-A1` boom) stands `Helios 2`'s forward cockpit shoulders (`R = 4.0 m`) and canards (`R = 5.5 m`) well clear of the `24.28 m` `PXL-E 'Mercury'` centrifuge ring (`Z = -29.2..-18.5 m`). `Helios 2`'s main wings sit `26 m` behind its nose (`Z = -65.4 m`), giving **`36.2 m` wing-to-centrifuge clearance**, **`65.7 m` wing-to-solar-truss clearance**, and **`360°` roll freedom**.
   - Directly behind the boarding hatch sits the `PPD-24 'Panorama'` observation lounge so station crew watch approaching shuttles glide straight in.
2. **ISS-Orthogonal Solar & Active Thermal Truss (`Z = +2.00 m`, `±X` span `54.02 m`):**
   - Like the real ISS P1/S1 (EATCS) and P4/S4 (SAW) trusses, the inboard thermal bays (`Mod 4P1/4S1`) deploy **`4× TCS-Large` + `4× XR-500` radiators horizontally along `±Z`**, while the outboard solar bays (`Mod 4P2/4S2`) deploy **`8× OKEB-45 'Nautilus'` blanket wings vertically along `±Y`** (`6.89 m` inter-wing pitch). Solar arrays and radiators are strictly orthogonal and can never shadow or strike each other.
   - Staggering the Central Core's `±Y` Science/Airlock ports (`Z = -2.0 m`) `4.0 m` forward of the `±X` Truss ports (`Z = +2.0 m`) eliminates radial collar interference and keeps the `RA-100` comms mast clear of truss swing.
3. **BIG 3-Way `90°` Propellant Depot (`Z = +8.45..+30.54 m`):**
   - Putting `351.7 t` of volatile propellants at the far aft end of a single `15 m` central `3.75 m` cylinder (`2× S3-14400` + `FL-S1`) isolates refueling traffic and plume impingement **`22.01 m` aft** of the Solar/Thermal Truss.
   - At the far manifold hub (`Z = +27.57 m`), three `14.6 m` radial `3.75 m` tank arms branch at **`90°` perpendicular to the spine and `120°` apart** (`0°/+Y` LFO, `120°` Cryo LH2/LH2O, `240°` Cryo LqdMethane/Methalox + MonoProp).
   - **Why `120°` tri-radial at `90°` to the spine:** (a) Three `3.75 m` `PXL-AR` + `Grande` collars sit on the same `Z` plane with `+1.22 m` structural clearance (`chord = 4.96 m > 3.74 m`), whereas `4× 90°` collars would clip; (b) the three `Clamp-O-Tron Sr.` tip berths sit `30.15–30.26 m` apart chord-to-chord (`R = 17.4–17.5 m`), allowing `Odysseus 1` (`12.6 m` dia) and two tankers to dock simultaneously with `>13 m` inter-ship margin; (c) lateral mass balances near the centerline (`CoM X = -0.62 m, Y = +0.98 m` across a `613 t` complex).
4. **Selective `3.75 m` Hero Core + `2.5 m` Reusable `Helios 2` Shuttle Fleet:**
   - Rather than forcing lightweight modules onto expendable `3.75 m` rockets, `3.75 m` hardware is reserved for the **7 Hero launches** (Command Core, Hab/ECLSS, Centrifuge/Terminal, Depot Spine, and 3 Depot Arms).
   - Science, Airlock/Cupola/ERV, both `30,000`-Snack Pantry Silos, and all four ISS Truss segments are sized as `2.5 m` modules inside `Helios 2`'s measured `CRG-120 + CRG-240` clear bay envelope (`14.96 m L × 6.00 m W × 3.80 m H`, `40+ t` LKO cap). **`8` of `15` assembly flights (`53%`) fly reusably inside `Helios 2` at `~$10.3k` net fuel per sortie**, cutting career launch cost dramatically.
5. **Nadir `Athena 3` ERV & Kerbin Cupola (`Mod 3B`):**
   - `PPD-12 Cupola` caps the `-Y` Nadir axis for an unobstructed downward view of Kerbin (mirroring ISS Tranquility's Cupola).
   - `Athena 3` parks on `Mod 3B`'s `-Z` berth (`Y = -5.84 m, Z = -4.03 m`, extending to `Z = -14.2 m` — `+2.0 m` below the Hab hull and `+6.2 m` aft of the Centrifuge ring) for fast separation without backing into the Core or Truss, while `PPD-EVAC-U-8` faces `-X` Port for dedicated EVA prep.

---

## 2. Systems Budgets: Crew, 20-Year ECLSS, Power, Thermal & Propellants

### Crew & 20-Year Closed-Loop Snacks ECLSS (`12`-Kerbal Baseline)

| Parameter | Requirement | B.A.S. Capacity | Margin / Notes |
|---|---|---|---|
| **Pressurized Crew Seats** | `>= 12` dedicated Hab | **`43` total** (`12` `PXL-1` + `14` `PXL-E` + `3` `R4NCH-3R` + `4` `PPD-24` + `5` `PXL-10` + `2` `MPL` + `2` `EVAC-U-8` + `1` `PPD-12`) | Nominal `12` crew + simultaneous `Helios 2` (4) + `Odysseus` (7) + `Athena 3` (4) |
| **Snacks Storage (`80%` Recycling)** | `>= 61,344` (`20.0` yr / `8,520 d` @ `7.2/d`) | **`66,000` Snacks** (`30k` `2LP` + `30k` `2LS` + `2,250` `S-4500` + `3,750` `PPD-CRG-3`) | **`9,167` days = `21.5` Kerbin years** (`+1.5` yr margin; `63,750` = `20.8` yr if `S-4500` removed for `FreeIva`) |
| **Soil Recycling Throughput** | `>= 36.0 Soil/day` (`12 × 3.0`) | **`87.0 Soil/day`** (`PXL-1` 12 + `R4NCH-3R` 3 @ `130%` + `PXL-E` 14 = `29` crew cap) | **`2.4×` margin**; Soil never backs up |

### Power, Eclipse Storage, Cryo ZBO & Active Thermal Balance

| Subsystem | Demand (Continuous) | B.A.S. Provision | Margin |
|---|---:|---:|---|
| **Cryo ZBO Cooling (Full Depot)** | `8.32 EC/s` (`7.20` LH2 + `1.13` CH4) | Covered by `1,000 EC/s` solar (`8× OKEB-45`) | `80×` orbit-avg (`~667 EC/s`) over ZBO |
| **Full Station Base Load** *(ZBO + `MPL` + ECLSS + `PXL-E` + Rad + Core)* | `~39–45 EC/s` (`~120 EC/s` w/ Ore Processor) | **`1,000 EC/s` peak** (`~667 EC/s` Kerbin orbit avg) | **`15×` base margin** (`5.5×` peak burst) |
| **LKO Eclipse Battery (`~14 min` max)** | `~37,800 EC` (`45 EC/s × 840 s`) | **`132,650 EC`** (`25k` Core + `55k` Truss + `27k` Depot + `25.6k` Modules) | **`> 49 min` (`3.5×` LKO eclipse)** |
| **Active Thermal Rejection** | `< 250 kW` nominal (`~700 kW` w/ docked `Odysseus`) | **`3,000 kW`** (`4× TCS-Large` `1,000 kW @ 400K` + `4× XR-500` `2,000 kW @ 1000K`) | **`4.3×` docked-NTR margin** |
| **Attitude Control (CMG Torque)** | High inertia (`613 t` wet) | **`293 kNm`** (`70` Core + `160` Trusses + `60` `2× RC-XL001` + `9` Cupola + `4× RC-L01`) | Zero-propellant attitude hold |

### Propellant Depot Capacity (`351.7 t` Depot + `15.1 t` Station RCS = `366.8 t` Total)

- **LFO (Spine + Arm A `0°/+Y`):** `22,680 LF / 27,720 Ox` (`252.0 t`)
- **Cryo LH2 / Hydrolox (Arm B `120°`, `Odysseus` Berth):** `143,964 u LqdHydrogen + 2,398 u Oxidizer` (`22.2 t`, `7.20 EC/s` ZBO)
- **Cryo LqdMethane / Methalox + MP (Arm C `240°`):** `56,250 u LqdMethane + 6,750 u Oxidizer` (`57.7 t`, `1.13 EC/s` ZBO) + `3,300 MP` (`13.2 t`)
- **Station-Wide MonoPropellant:** `8,720 MP` (`34.9 t` across Depot Spine `1,650`, Arm C `3,300`, Trusses `1,580`, Modules `2,190`)

---

## 3. Ground-Truth `FreeIva` Shirt-Sleeve Walkthrough & Blocker Audit

Audited directly against `GameData/FreeIva/` (`MarkIVSystem/`, `SSPX/Configs/`, `Squad/PartCfgs/`, `ReStockPlus/`, `RealChute.cfg`) and compiled `ModuleManager.ConfigCache` (`StationPartsExpansionReduxIVAs` is installed, so all `FreeIva_sspx-*` corridor IVAs are active).

### Corridor-by-Corridor Passability Matrix

| Route / Zone | Part Sequence | Current `FreeIva` Status | Ground-Truth Finding & Required Action / Swap |
|---|---|---|---|
| **1. `Helios 2` -> `Mod 2B` Terminal** (`Z = -39.4 -> -18.1 m`) | `mk4cockpit-1` (`top03`) -> `mk4nose-docking` (`Cone_Open`) -> `dockingPort2` -> `PPD-PAS` -> `RC-L01` -> **`RCSTank1-2`** -> `PPD-A1` -> `PPD-24` -> `PXL-2A` -> `PXL-E 'Mercury'` -> `Grande` | **PASSABLE (1 VAB toggle)** | Every part has `ModuleFreeIva`. **Action:** Switch `RCSTank1-2` B9 `FreeIva_fuelSwitch` to **Passable** in VAB (`-25%` MP -> `562.5 MP`, `-0.75 t` wet) and deploy `PXL-E 'Mercury'` (`requireDeploy = true`) + open `mk4nose-docking`. |
| **2. `Mod 2B` -> `Mod 2A` Hab Spine** (`Z = -18.1 -> -4.28 m`) | `Grande` -> `RC-XL001` -> **`service-tank-375`** -> `PXL-T2` -> **`snackTin4500`** -> `PXL-R4NCH-3R` -> `PXL-1 'Hostel'` -> `Grande` | **BLOCKED (2 parts)** | **Blocker #1:** `service-tank-375` (`FL-T9000`) has `FI = 0`. **Swap:** Replace with `sspx-habitation-375-3` (`PXL-3 'Asylum'`, `FI = 1`, `1,500 MP` B9, `+6` crew) OR delete inline & mount `4× rcsTankRadialLong` radially.<br>**Blocker #2:** `snackTin4500` (`S-4500`) has `FI = 0`. **Swap:** Delete inline `S-4500` (`63,750` Snacks remain = **`20.8` yr >= `20` yr**; `1,600` Soil capacity remains inside `PXL-1`/`R4NCH-3R`/`PXL-E`) OR swap to `sspx-cargo-container-25-2` (`PPD-CRG-2`, `7,500` Snacks, `FI = 1`). |
| **3. `Mod 2A` -> `Mod 2LP/2LS` Pantry Silos** (`±X` at `Z = -14.4 m`) | `PXL-T2` side wall -> **`PPD-AR`** -> `Sr.` -> `2× PPD-CRG-1` (`FI = 1`) -> `RC-L01` -> `Sr.` | **BLOCKED at hub** | **Blocker #3A:** `sspx-tube-375-2` (`PXL-T2`) only has `top`/`bottom` axial hatches in `FreeIva`, and `sspx-attach-25-1` (`PPD-AR`) has `FI = 0`! Inside the silos, `PPD-CRG-1` has full walk-through cargo racks (`FreeIva_sspx-cargo-container-25-1-iva`). **Swap:** Replace `PXL-T2` + `2× PPD-AR` with **`PXL-PPD Flat` (`FI = 1`) -> `PPD-MULT` (`sspx-hub-25-1`, `FI = 1` 6-way!) -> `PXL-PPD Flat` (`FI = 1`)** (`±X` hub faces connect directly to `Sr.`). |
| **4. `Mod 2A` -> `Mod 1` Core -> `PXL-10` Control** (`Z = -4.28 -> +6.7 m`) | `Grande` -> `PXL-T1` -> `PXL-10 'Harbour'` -> `RC-XL001` -> `2× Z-10K` | **PASSABLE axially** | All 6 inline parts have `FI = 1` (`Z-10K` and `RC-XL001` both have ReStockPlus `passThroughNodeA/B`). |
| **5. `Mod 1` Core -> `Mod 3A` Science & `Mod 3B` Airlock/Cupola/`Athena 3`** (`±Y` at `Z = -2.0 m`) | `PXL-T1` side wall -> **`PPD-AR`** -> `Sr.` -> `Mod 3A` (`MPL-LG-2`) & `Mod 3B` (`RC-L01` -> `PPD-CRG-3` -> `PPD-MULT` -> `PPD-12` / `EVAC-U-8` / `Athena 3` via `RC_stack`!) | **BLOCKED at Core hub** *(Mod 3A & 3B interiors are 100% passable!)* | **Blocker #3B:** Same as #3A — `PXL-T1` lacks side hatches and `PPD-AR` has `FI = 0`. Once inside `Mod 3A` or `Mod 3B`, **100% is passable**, including **`Mod 3B` -> `PPD-PAS Flat` -> `dockingPort2` -> `Athena 3` `RC_stack` (`RealChute.cfg` pass-through!) -> `Mk3B 'Pandora'` cockpit**! *(Note: `PAS-T 'Oculus'` on `Mod 3A` is an external uncrewed sensor, `FI = 0`, operated from `MPL-LG-2`.)* **Swap:** Replace `Mod 1`'s fore `±Y` collar on `PXL-T1` with **`PXL-PPD Flat` (`FI = 1`) -> `PPD-MULT` (`FI = 1`, `±Y` faces = `IF-ZENITH`/`IF-NADIR`!) -> `PXL-PPD Flat` (`FI = 1`) -> `PXL-T3` (`±X` `PPD-AR` for unpressurized trusses)**. |
| **6. `Mod 1` Aft -> `Mod 5 / 6A–C` Propellant Depot** (`Z = +7..+30 m`) | `2× Z-10K` -> `service-tank-375` (`FI = 0`) -> `Grande` -> `Size3LargeTank` (`FI = 0`) | **INTENTIONALLY SEALED** | Bulk rocket propellant tanks (`S3-14400`, `H375-72`) are unpressurized tankage (`FI = 0`). The aft pressure bulkhead at `PXL-10 'Harbour'` cleanly separates shirtsleeve habitat from the cryogenic fuel farm. |
| **7. `Mod 1` `±X` -> `Mod 4P/4S` Solar & Thermal Trusses** | `PPD-AR` -> `Sr.` -> `truss-octo-docking-25` (`FI = 0`) | **INTENTIONALLY SEALED** | Exterior power/radiator truss is unpressurized structure (EVA maintenance only). *(Optional upgrade: `truss-octo-adapter-crew-01` + `truss-octo-crew-01` + `truss-octo-docking-octo` all support `FI = 1` if a shirtsleeve truss corridor is ever desired.)* |

### Resulting Shirt-Sleeve Walkthrough (After Applying the 3 Swaps + 1 PAW Toggle)

> Unbuckle in `Helios 2`'s `Thunderhawk` flight deck -> float forward through the open `mk4nose-docking` airlock into `Mod 2B` -> pass through the passable `FL-R750` & `PPD-A1` docking corridor -> pause in the `360°` `PPD-24 'Panorama'` arrival lounge -> glide down the `PXL-E 'Mercury'` central shaft (or climb any of its 4 radial ladders into the `24.3 m` spin-G hab ring) -> enter `Mod 2A` through `IF-HAB-FORE` -> branch `±X` at the Pantry `PPD-MULT` node directly inside the `60,000`-Snack `PPD-CRG-1` walk-through cargo racks -> float aft through `PXL-R4NCH-3R` Hydroponics and `PXL-1 'Hostel'` (`12` crew quarters) -> enter `Mod 1`'s central `PPD-MULT` junction:
> - **Up (`+Y`):** into `Mod 3A`'s `MPL-LG-2` Science Lab.
> - **Down (`-Y`):** through `Mod 3B`'s `PPD-CRG-3` tool locker into the Nadir `PPD-MULT` -> gaze straight down at Kerbin in the `PPD-12 Cupola`, suit up in `PPD-EVAC-U-8`, or evacuate straight into `Athena 3`'s `Pandora` cabin through `RealChute`'s pass-through stack chute.
> - **Aft (`+Z`):** into `PXL-10 'Harbour'` Station Control Centre overseeing the `352 t` propellant farm beyond the aft pressure bulkhead.

---

## 4. Orbital Assembly Sequence (`15` Launches — `200 × 200 km, 0.0°` LKO)

1. **Phase I — Core & Life Support (Launches 1–5):**
   - `L1` **`Mod 1 Core`** (`Kronos 1`, `18.6 t`) establishes the `200 km` orbit (`70 kNm` RW, `25k EC`).
   - `L2` **`Mod 2A Hab & ECLSS`** (`Kronos 1`, `25.1 t`) docks to `IF-FORE` (`-Z`), bringing `15` seats & `80%` ECLSS online.
   - `L3–L4` **`Mod 2LP` & `Mod 2LS` Pantry Silos** (`2× Helios 2` bay, `39.6 t` ea) dock `±X` on `Mod 2A` (`+60,000` Snacks).
   - `L5` **`Mod 2B Centrifuge & Helios 2 Terminal`** (`Kronos 1`, `25.6 t`) docks to `IF-HAB-FORE`, opening the dedicated `Helios 2` nose berth (deploy `PXL-E` ring after docking).
2. **Phase II — Science, Airlock & ISS Power/Thermal Trusses (Launches 6–11 — All `6` via Reusable `Helios 2` Bay!):**
   - `L6` **`Mod 3A Science & Comms`** (`Helios 2`, `10.2 t`) -> `IF-ZENITH` (`+Y`, activates `100G` `RA-100` trunk).
   - `L7` **`Mod 3B Airlock, Cupola & ERV`** (`Helios 2`, `11.2 t`) -> `IF-NADIR` (`-Y`; `Athena 3` ERV & first crew arrive via `Helios 2` after `L11`).
   - `L8–L9` **`Mod 4P1` & `Mod 4S1` Thermal/CMG Trusses** (`2× Helios 2`, `9.4 t` ea) -> `IF-PORT/STBD` (`3,000 kW` active radiators, `+55k EC`, `+110 kNm`).
   - `L10–L11` **`Mod 4P2` & `Mod 4S2` Solar Array Trusses** (`2× Helios 2`, `3.9 t` ea) -> `IF-PORT/STBD-OUTBOARD` (`1,000 EC/s` deployed **before** cryogenic tanks arrive!).
3. **Phase III — Big 3-Way `90°` Propellant Depot (Launches 12–15):**
   - `L12` **`Mod 5 Depot Spine & 3-Way Hub`** (`Kronos 1` dry LFO `37.0 t` or `Titan 2` 50% wet `109.0 t`) -> `IF-AFT` (`+Z`).
   - `L13` **`Mod 6A LFO Arm`** (`Kronos 1` dry `15.9 t` or `Titan 2` 100% wet `123.9 t`) -> `IF-DEPOT-LFO` (`0°/+Y`).
   - `L14` **`Mod 6B Cryo LH2 Arm`** (`Kronos 1` **100% full wet** `28.2 t`) -> `IF-DEPOT-LH2` (`120°`, `Odysseus 1` berth; `7.20 EC/s` ZBO immediately backed by `1,000 EC/s` solar + `132.7k EC`).
   - `L15` **`Mod 6C Cryo Methalox + MP Arm`** (`Titan 2` **100% full wet** `83.3 t` or `Kronos 1` 60% wet `54.9 t`) -> `IF-DEPOT-CH4` (`240°`).

---

## 5. Tech-Tree Notes & Future Upgrade Hooks

All `318` parts are **100% unlocked** at `94/145` nodes (`0` science needed to start construction). When `Specialized Fuel Storage` (`1,000 sci`), `Cutting-Edge Solar` (`1,000 sci`), and `Long Term Habitation` (`1,000 sci`) are later unlocked, the exposed aft `3.75 m` `Grande` trunk port (`Z = +29.92 m`), outboard `octo` truss tip ports (`|X| = 27.01 m`), and outer `Sr.` Pantry caps (`|X| = 11.51 m`) allow bolt-on `H375-144`/`H500` deep-space LH2 expansion, `OKEB-100` megawings, and `3.75 m` `PXL-CRG` logistics without rebuilding a single launched module.
