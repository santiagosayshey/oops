# B.A.S. v2 — Design Philosophy, Systems Engineering & FreeIva Walkthrough

> **Blueprint:** [`bas_assembled.json`](file:///home/schau/code/ksp/docs/blueprints/bas_assembled.json) (`330` parts | `190.44 t` dry / `626.63 t` full wet | Stowed `54.0 × 24.9 × 64.1 m` / Deployed `54.0 × 30.0 × 64.1 m`)
> **Interface Spec:** [`spec.md`](file:///home/schau/code/ksp/docs/blueprints/bas/spec.md) (`15` standalone modules | `14/14` interfaces `<= 0.01 mm`, `0` stowed & `0` deployed 3D SAT overlaps, `0` `.mu` fallbacks, `100%` unlocked tech @ `94/145` nodes, `100%` `FreeIva` shirt-sleeve passable)
> **Candidate Program Names:** **Olympus Station** · **Hestia 2 (Hestia Prime)** · **Aegis Orbital Complex** · **Hephaestus Yard** · **Hyperion Gateway**

---

## 1. v2 Architectural Evolution: "Unified 6-Way Hub, Full-3.75 m Front, Zero FreeIva Blockers"

B.A.S. v2 upgrades the v1 station across five major structural, ergonomic, and `FreeIva` fronts while keeping all `15` Craft Studio `/studio` module IDs intact:

```text
                               ZENITH (+Y)
                                    │
                  [Mod 3A: PXL-2 'Fate' Lab + PXL-9 'Vista' Dome]  ← 3.75m Kronos 1 Hero
                   (3-Sci 1,500-Data Lab, 360° Dome, Oculus, SENTINEL, RA-100)
                                    │
    Mod 2LP (30k Snacks) ◄══[Unified 6-Way Hub]══► Mod 2LS (30k Snacks)
      (Helios 2 Bay, -X)     (PPD-MULT @ Z=0)       (Helios 2 Bay, +X)
                                    │
      FORE (-Z: Crew & Shuttle)     │              AFT (+Z: Thermal/Solar + Big Depot)
  ◄─────────────────────────────────┼──────────────────────────────────────────────────────►
  Helios 2 Berth @ Z=-25.00m        │ Core Spine (Z=0..+17.3m)    Mod 5 Spine     3-Way 90° Hub @ Z=+36.38m
  ├── Compact 3.75->1.25m Cap       │ ├── PXL-10 'Harbour'        ├── 2× S3-14400 ├── Arm A (0°/+Y):  LFO + [G/Sr/1.25]
  ├── PXL-3 'Asylum' + PXL-2 'Shelter'├── PXL-T1 (+14.9m standoff)└── FL-S1       ├── Arm B (120°):   LH2 + [G/Sr(Odys)/1.25]
  ├── PXL-F 'Pilgrim' (20.0m ring)  │ └── ±X Truss @ Z=+14.91m                    ├── Arm C (240°):   CH4/MP + [G/Sr/1.25]
  └── Mod 2A: Hostel+R4NCH+Asylum   │     (TCS-Large +2.66m clear of Pantries!)   └── Aft +Z Trunk:   Unobstructed 3.75m Grande
                                    │
                  [Mod 3B: Nadir Airlock, Cupola & Athena 3 ERV]   ← 2.5m Helios 2 Bay
                   (PPD-A3, PPD-CRG-3, PPD-MULT, EVAC-U-8, PPD-12, Athena 3 @ -Z)
                                    │
                               NADIR (-Y)
```

### Five v2 Key Engineering Improvements

1. **Unified 6-Way `FreeIva` Core Hub (`Z = 0.00 m`) with Verified Deployed Radiator Clearance:**
   - Zenith Science (`Mod 3A`), Nadir Airlock/Cupola/ERV (`Mod 3B`), and Port/Starboard `30,000`-Snack Pantry Silos (`Mod 2LP`/`2LS`) now all converge directly on **one** `100% FreeIva`-passable `PXL-PPD Flat -> PPD-MULT -> PXL-PPD Flat` junction on `Mod 1 Core` (eliminating `Mod 2A`'s separate pantry hub and all `PPD-AR` blockers on pressurized routes).
   - Pushing `Mod 1 Core`'s aft `±X` Solar/Thermal Truss anchor (`PXL-T2`) **`14.91 m` aft** (`Z = +14.91 m`) gives the fully deployed **`foldingRadLarge` (`TCS-Large`, `10.83 m` fore reach)** **`+2.66 m` clearance** and **`radiator-universal-2` (`XR-500`, `9.50 m` reach)** **`+3.99 m` clearance** ahead to the Pantry Silos (`Z = [-1.41, +1.41] m`), plus **`+8.67 m` clearance** aft to the 3-way Depot Arms (`Z_min = +34.41 m`).
2. **`PXL-F 'Pilgrim'` Centrifuge (`sspx-expandable-centrifuge-375-2`, `11.25 t`, `18.03/20.04 m` ring):**
   - Replaces the bulky `15.75 t` `PXL-E 'Mercury'` with the sleeker, lighter `11.25 t` `PXL-F 'Pilgrim'` (`5.53 m` stowed launch envelope, `10` deployed crew, `SoilRecycler(10)`, `FreeIva` top/bottom + 3 spokes).
   - Its deployed ring (`Z = [-18.89, -17.13] m`, `R_max = 10.02 m`) stays **`+4.95 m` ahead of `Athena 3` ERV** (`2.06 m` exact minimum 3D submesh clearance), **`+15.72 m` ahead of the Pantry Silos**, and **`+21.21 m` ahead of deployed `TCS-Large`**.
3. **Full `3.75 m` `Helios 2` Entrance (Zero `2.5 m` Snout, Zero `PPD-24`):**
   - `GameData/FreeIva/SSPX/Configs/sspx-cupola-375-1.cfg` confirms `PXL-9 'Vista'` is an end-cap dome (`bottom` hatch only, no `top` hatch), so placing it inline would block `FreeIva` entry from `Helios 2`.
   - Instead, `PXL-9 'Vista'` crowns `Mod 3A`, while `Mod 2B` replaces `PPD-24 + PPD-A1 + FL-R750` with a full `3.75 m` `100% FreeIva`-passable arrival vestibule (**`PXL-2 'Shelter'` + `PXL-3 'Asylum'` `1,500 MP` + `RC-XL001`**) capped by a compact `3.75 m -> 1.25 m` nose port (`PXL-2A Conical` + `PPD-PAS Flat` + `dockingPort2`) at `Z = -25.00 m`.
   - `Helios 2` parks cleanly in empty `-Z` space (`Z = -25.00..-58.60 m`, `0` intrusions) with **`6.11 m` nose-to-`Pilgrim`-ring standoff**, **`28.11 m` wing-to-`Pilgrim` clearance**, **`61.9 m` wing-to-truss clearance**, and **`360°` roll freedom**.
4. **Upgraded Zenith Science & Observatory (`Mod 3A`: `PXL-2 'Fate'` + `PXL-9 'Vista'`, No Tarsier) + Clean `Mod 3B`:**
   - `Mod 3A` upgrades from stock `MPL-LG-2` to **`PXL-2 'Fate'`** (`3` Scientists, `1,500` Data = `2×` stock) topped by the **`PXL-9 'Vista'` `360°` Astrogation Observatory Dome** (`4` crew, `sspxVisualObservation`, `20 kNm`) and a slim `0.65 m` open-girder zenith mast (`trussAdapter -> trussPiece3x -> trussAdapter -> RA-100`) carrying `PAS-T 'Oculus'`, `SENTINEL Infrared Telescope`, `MS-R` Multispectral, `M4435`, `SC-9001R`, `2× ESU`, `Goo`/`Gravioli`/`2HOT`/`PresMat`, `Magnetometer` (deploys `+6.06 m` aft at `Y = +8.8 m`), `88-88`, `HG-55`, `RA-X3`, and `2× 16-S`. Because `PXL-2 'Fate'` is `4.037 m` wide (`> 3.80 m` `Helios 2` bay height), `Mod 3A` launches honestly on **`Kronos 1`** (`12.86 t << 57 t` cap).
   - `Mod 3B` adds a `0.97 m` `PPD-A3` standoff spacer while staying cleanly inside `Helios 2`'s Mk4 bay (`6.93 × 5.45 × 3.57 m <= 14.96 × 6.00 × 3.80 m`, `11.61 t <= 40 t`), keeping `PPD-EVAC-U-8` **`+3.26 m` below Port Pantry**, `Athena 3` ERV **`+2.05 m` below Hab & `+4.95 m` aft of `Pilgrim`**, and Backup Taxi **`+4.58 m` below Stbd Pantry**.
5. **Unobstructed `+Z` Grande Tug Trunk & Rigid 3-Size Depot Arm Tips (`Mod 5` + `6A/6B/6C`):**
   - `Mod 5`'s dead-center `+Z` `3.75 m` `Grande` trunk (`Z = +38.73 m`) stays 100% unobstructed for a future dockable tug.
   - Each of the `3` depot arm tips (`Mod 6A/6B/6C`) steps up to full `3.75 m` `RC-XL001` (`+30 kNm`, `+5k EC` ea) and mounts **rigid `3.75 m` Grande (outboard tip) + `2.5 m` Sr. (`+Z` Aft) + `1.25 m` (`+X` CW pinwheel tangent via `PAS-AR`)** — zero robotics! `Odysseus 1` docks on `Mod 6B`'s `+Z` `Sr.` berth (`R = 12.59 m` from spine, `+2.55 m` radial clear of the central `+Z` Grande trunk).

---

## 2. Systems Budgets: Crew, 20-Year ECLSS, Power, Thermal & Propellants

### Crew & 20-Year Closed-Loop Snacks ECLSS (`12`-Kerbal Baseline)

| Parameter | Requirement | B.A.S. v2 Capacity | Margin / Notes |
|---|---|---|---|
| **Pressurized Crew Seats** | `>= 12` dedicated Hab | **`58` total** (`Mod 1`: 5 `Harbour` · `Mod 2A`: 12 `Hostel` + 3 `R4NCH-3R` + 6 `Asylum` · `Mod 2B`: 10 `Pilgrim` + 6 `Shelter` + 6 `Asylum` · `Mod 3A`: 3 `Fate` + 4 `Vista` · `Mod 3B`: 2 `EVAC-U-8` + 1 `PPD-12`) | Nominal `12` crew + simultaneous `Helios 2` + `Odysseus` + `Athena 3` |
| **Snacks Storage (`80%` Recycling)** | `>= 61,344` (`20.0` yr @ `7.2/d`) | **`63,750` Snacks** (`30k` `2LP` + `30k` `2LS` + `3,750` `3B` `PPD-CRG-3`) | **`8,854` days = `20.78` Kerbin years** (`+0.78` yr margin; zero `snackTin4500`!) |
| **Soil Recycling Throughput** | `>= 36.0 Soil/day` (`12 × 3.0`) | **`129.0 Soil/day`** (`43`-Kerbal cap across `Hostel`/`R4NCH`/`2× Asylum`/`Pilgrim`/`Shelter`, `2,300` Soil buffer) | **`3.58×` margin** |

### Power, Eclipse Storage, Cryo ZBO & Active Thermal Balance

| Subsystem | Demand (Continuous) | B.A.S. v2 Provision | Margin |
|---|---:|---:|---|
| **Cryo ZBO Cooling (Full Depot)** | `8.32 EC/s` (`7.20` LH2 + `1.13` CH4) | Covered by `1,000 EC/s` solar (`8× OKEB-45`) | `80×` orbit-avg (`~667 EC/s`) over ZBO |
| **Full Station Base Load** *(ZBO + `Fate` + ECLSS + `Pilgrim` + Rad + Core)* | `~40–46 EC/s` | **`1,000 EC/s` peak** (`~667 EC/s` LKO avg) | **`~15×` base margin** |
| **LKO Eclipse Battery (`~14 min` max)** | `~38,600 EC` | **`138,650 EC`** (`25.5k` Core + `55k` Truss + `30k` Depot + `28.2k` Hab/Sci/Pantry) | **`> 50 min` (`3.6×` LKO eclipse)** |
| **Active Thermal Rejection** | `< 250 kW` nominal (`~700 kW` w/ `Odysseus`) | **`3,000 kW`** (`4× TCS-Large` `1,000 kW` + `4× XR-500` `2,000 kW`) | **`4.3×` docked-NTR margin** |
| **Attitude Control (CMG Torque)** | High inertia (`627 t` wet) | **`435 kNm`** (`70` Core + `160` Truss + `120` Depot `4× RC-XL001` + `60` `Mod 2A/2B` + `21.5` `Mod 3A` + `10.5` `Mod 3B` + `3` Pantries) | Propellant-free hold |

### Propellant Depot & Station RCS (`351.7 t` Depot + `20.8 t` Station MP = `372.5 t` Total)

- **LFO (Spine + Arm A `0°/+Y`):** `22,680 LF / 27,720 Ox` (`252.0 t`)
- **Cryo LH2 / Hydrolox (Arm B `120°`):** `143,964 u LqdHydrogen + 2,398 u Oxidizer` (`22.2 t`, `7.20 EC/s` ZBO)
- **Cryo LqdMethane / Methalox + MP (Arm C `240°`):** `56,250 u LqdMethane + 6,750 u Oxidizer` (`57.7 t`, `1.13 EC/s` ZBO) + `3,300 MP` (`13.2 t`)
- **Station-Wide MonoPropellant:** **`10,140 MP`** (`40.6 t` across Depot `4,950` + `2× Asylum` `3,000` + Trusses `1,580` + Core/Sci/Pantries `610`)

---

## 3. Verified `100% FreeIva` Shirt-Sleeve Walkthrough (Automated Audit: `5/5` Corridors PASS, Zero Toggles)

Every pressurized corridor is verified programmatically by `stitch_station.py` against compiled `ModuleManager.ConfigCache`:

| Route | Part Chain | Status |
|---|---|---|
| **1. `Helios 2` -> Core Hub -> `Harbour`** (`19` parts) | `mk4cockpit` -> `mk4nose-docking` -> `dockingPort2` -> `PPD-PAS Flat` -> `PXL-2A` -> `RC-XL001` -> `PXL-3 'Asylum'` -> `PXL-2 'Shelter'` -> `PXL-F 'Pilgrim'` *(deployed)* -> `Grande` <-> `Grande` -> `RC-XL001` -> `PXL-3 'Asylum'` -> `PXL-R4NCH-3R` -> `PXL-1 'Hostel'` -> `Grande` <-> `Grande` -> `PXL-PPD Flat` -> **`PPD-MULT` (6-Way Core Hub)** -> `PXL-PPD Flat` -> `PXL-10 'Harbour'` | **100% PASS (0 B9 toggles!)** |
| **2. Core Hub -> Port/Stbd `30k` Pantries** (`7` parts ea) | `PPD-MULT` -> `Sr.` <-> `Sr.` -> `2× PPD-CRG-1` (walk-through cargo racks) -> `RC-L01` -> Outer `Sr.` | **100% PASS** |
| **3. Core Hub -> Zenith `Fate` Lab & `Vista` Dome** (`7` parts) | `PPD-MULT` -> `Sr.` <-> `Sr.` -> `RC-L01` -> `PXL-2A Conical` -> `PXL-2 'Fate'` Lab -> **`PXL-9 'Vista'` Astrogation Dome** *(end-cap)* | **100% PASS** |
| **4. Core Hub -> Nadir Cupola / Airlock / `Athena 3`** (`13` parts) | `PPD-MULT` -> `Sr.` <-> `Sr.` -> `RC-L01` -> `PPD-A3` -> `PPD-CRG-3` -> Nadir `PPD-MULT` -> `PPD-12 Cupola` / `PPD-EVAC-U-8` / `PPD-PAS Flat` -> `dockingPort2` -> `Athena 3` `Pandora` (via `RC_stack`) | **100% PASS** |
| **5. Aft Unpressurized Zones** | `PXL-T2` `±X` Truss bulkheads (`Mod 4P/4S`) & `Mod 5/6A–C` Propellant Depot | **Intentionally Sealed** |

---

## 4. Orbital Assembly Sequence (`15` Launches — `200 × 200 km, 0.0°` LKO)

1. **Phase I — Unified Core, Hab, Pantries & `Pilgrim` (`L1–L5`):**
   - `L1` **`Mod 1 Core`** (`Kronos 1`, `24.7 t`) establishes the `200 km` orbit and Unified 6-Way Hub.
   - `L2` **`Mod 2A Hab & ECLSS`** (`Kronos 1`, `26.5 t`, unflared `5.0 m` fairing) docks to `IF-FORE` (`-Z`).
   - `L3–L4` **`Mod 2LP` & `Mod 2LS` Pantry Silos** (`2× Helios 2` bay, `39.6 t` ea) dock `±X` directly onto `Mod 1 Core`'s 6-Way Hub (`+60,000` Snacks).
   - `L5` **`Mod 2B Pilgrim & Full 3.75 m Helios 2 Terminal`** (`Kronos 1`, `28.1 t`, `5.8 m` flare) docks to `IF-HAB-FORE` (deploy `Pilgrim` post-dock).
2. **Phase II — Science Observatory, Nadir ERV & ISS Power/Thermal Trusses (`L6–L11`):**
   - `L6` **`Mod 3A Fate Lab, Vista Dome & Comms`** (`Kronos 1`, `12.9 t`) -> `IF-ZENITH` (`+Y`, activates `100G` `RA-100`).
   - `L7` **`Mod 3B Airlock, Cupola & ERV`** (`Helios 2` bay, `11.6 t`) -> `IF-NADIR` (`-Y`).
   - `L8–L9` **`Mod 4P1` & `Mod 4S1` Thermal/CMG Trusses** (`2× Helios 2` bay, `9.4 t` ea) -> `IF-PORT/STBD` (`Z = +14.91 m`, `3,000 kW` radiators).
   - `L10–L11` **`Mod 4P2` & `Mod 4S2` Solar Trusses** (`2× Helios 2` bay, `3.9 t` ea) -> `IF-PORT/STBD-OUTBOARD` (`1,000 EC/s` deployed **before** cryo tanks!).
3. **Phase III — Big 3-Way `90°` Propellant Depot (`L12–L15`):**
   - `L12` **`Mod 5 Depot Spine & 3-Way Hub`** (`Kronos 1` dry `37.0 t` or `Titan 2` 50% wet `109.0 t`) -> `IF-AFT` (`+Z`).
   - `L13` **`Mod 6A LFO Arm`** (`Titan 2` 100% wet `124.2 t` or `Kronos 1` dry `16.2 t`) -> `IF-DEPOT-LFO` (`0°/+Y`).
   - `L14` **`Mod 6B Cryo LH2 Arm`** (`Kronos 1` **100% wet** `28.5 t`) -> `IF-DEPOT-LH2` (`120°`, `Odysseus 1` berth).
   - `L15` **`Mod 6C Cryo Methalox + MP Arm`** (`Titan 2` **100% wet** `83.6 t` or `Kronos 1` 60% wet `55.2 t`) -> `IF-DEPOT-CH4` (`240°`).
