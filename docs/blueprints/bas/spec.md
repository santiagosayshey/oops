# B.A.S. v2 — 3.75 m Modular Orbital Station Architecture & Docking Interface Contract

> **Program Designation:** `OOPS-BAS-02` (Suggested Names: **Aegis Orbital Complex**, **Olympus Station**, **Helios Gateway**, **Valkyrie Yard**, **Hestia 2 / Hestia Prime**)
> **Baseline Orbit:** `200 × 200 km` Equatorial LKO (`0.0°` inc — zero plane-change rendezvous for `Helios 2`, `Athena 3`, `Kronos 1`, `Titan 2`, and `Odysseus 1`)
> **Tech Compliance:** **100% UNLOCKED** (`94/145` nodes in OOPS career save) | **0 `.mu` mesh fallbacks** | **100% `FreeIva` Shirt-Sleeve Passable** (zero B9 toggles needed)

---

## 1. Global Coordinate Frame & Assembly Convention

- **Blueprint Mode:** `"mode": "vab"` (Three.js Right-Handed: `+Y` = Zenith / Up, `-Y` = Nadir / Kerbin-facing, `+X` = Starboard, `-X` = Port, `+Z` = Aft / Propellant Depot, `-Z` = Fore / Habitation & `Helios 2` Terminal).
- **World Origin `(0.0000, 0.0000, 0.0000)`:** Exact center of `Mod 1 Core`'s **Unified 6-Way `FreeIva` Core Hub** (`PPD-MULT`, `sspx-hub-25-1`, `local Y = 2.2820 m`).
- **Standalone Module Convention (Mandatory for ALL `mod_*.json`):**
  - Every standalone `mod_*.json` is built **upright vertically along local `+Y`** (its real VAB launch stack).
  - Every **child module** places its **root mating docking port at the bottom (`Y = 0.0000`)**, inverted (`rot3d_deg = [0.0, 0.0, 180.0]`) so its `node_stack_top` docking ring face sits at exact local **`(0.0000, 0.0000, 0.0000)`** pointing **`-Y`**.
  - Every part entry uses `"count": 1` with explicit `pos3d` and `rot3d_deg` generated via [`bas_math.py`](file:///home/schau/code/ksp/docs/blueprints/bas/bas_math.py).
  - Every module JSON carries `"id": "bas_mod_<name>"` matching its symlink `docs/blueprints/bas_mod_<name>.json -> bas/mod_<name>.json` for Mission Control V5 `/studio`.

### Exact `unity_euler_to_three_quat` Basis Reference (Verified by `verify_transforms.py`)

| Target World Direction (Local `+Y` maps to) | `rot3d_deg` | Local `+X` maps to | Local `+Z` maps to |
|---|---|---|---|
| `+Y` (Zenith / Up / Depot Arm A `0°`) | `[0.0, 0.0, 0.0]` | `(+1, 0, 0)` | `(0, 0, +1)` |
| `-Y` (Nadir / Down / Inverted Port) | `[0.0, 0.0, 180.0]` | `(-1, 0, 0)` | `(0, 0, +1)` |
| `+X` (Starboard Pantry / Truss) | `[0.0, 0.0, -90.0]` | `(0, -1, 0)` | `(0, 0, +1)` |
| `-X` (Port Pantry / Truss) | `[0.0, 0.0, 90.0]` | `(0, +1, 0)` | `(0, 0, +1)` |
| `+Z` (Aft / Core Spine / Depot Spine) | `[-90.0, 0.0, 0.0]` | `(+1, 0, 0)` | `(0, -1, 0)` |
| `-Z` (Fore / Habitation & `Helios 2`) | `[90.0, 0.0, 0.0]` | `(+1, 0, 0)` | `(0, +1, 0)` |
| Depot Arm B (`120°`, `+X/-Y`, `90°` to `+Z`) | `[0.0, 0.0, -120.0]` | `(-0.5, -0.866, 0)` | `(0, 0, +1)` |
| Depot Arm C (`240°`, `-X/-Y`, `90°` to `+Z`) | `[0.0, 0.0, 120.0]` | `(-0.5, +0.866, 0)` | `(0, 0, +1)` |

---

## 2. Master Docking Interface Contract (All 14 Module-to-Module Interfaces, `<= 0.01 mm` Error)

`Mod 1 (bas_mod_1_core)` is placed in the assembled station with its Unified 6-Way `PPD-MULT` Core Hub center (`local Y = 2.2820 m`) at world **`(0.0000, 0.0000, 0.0000)`** and rotation **`[-90.0, 0.0, 0.0]`** (so local `Y` maps to world `Z = Y - 2.2820`, local `-Z` maps to world `+Y`, local `+Z` maps to world `-Y`, local `+X` maps to world `+X`).

| Interface ID | Parent Module | Child Module | Port Part & `nodeType` | World Mate Face `(X, Y, Z)` [m] | Outward Normal | Child World `rot3d_deg` |
|---|---|---|---|---|---|---|
| `IF-FORE` | `mod_1_core` | `mod_2a_hab_eclss` | `restock-docking-375-1` (`size3`) | `(0.0000, 0.0000, -2.2820)` | `(0, 0, -1)` | `[90.0, 0.0, 0.0]` |
| `IF-HAB-FORE` | `mod_2a_hab_eclss` | `mod_2b_centrifuge_berth` | `restock-docking-375-1` (`size3`) | `(0.0000, 0.0000, -11.2550)` | `(0, 0, -1)` | `[90.0, 0.0, 0.0]` |
| `IF-ECLSS-PORT` | `mod_1_core` *(Unified 6-Way Hub)* | `mod_2lp_snacks_port` | `dockingPortLarge` (`size2`, direct on `PPD-MULT`) | `(-1.7720, 0.0000, 0.0000)` | `(-1, 0, 0)` | `[0.0, 0.0, 90.0]` |
| `IF-ECLSS-STBD` | `mod_1_core` *(Unified 6-Way Hub)* | `mod_2ls_snacks_stbd` | `dockingPortLarge` (`size2`, direct on `PPD-MULT`) | `(+1.7720, 0.0000, 0.0000)` | `(+1, 0, 0)` | `[0.0, 0.0, -90.0]` |
| `IF-ZENITH` | `mod_1_core` *(Unified 6-Way Hub)* | `mod_3a_science_comms` | `dockingPortLarge` (`size2`, direct on `PPD-MULT`) | `(0.0000, +1.7720, 0.0000)` | `(0, +1, 0)` | `[0.0, 0.0, 0.0]` |
| `IF-NADIR` | `mod_1_core` *(Unified 6-Way Hub)* | `mod_3b_airlock_erv` | `dockingPortLarge` (`size2`, direct on `PPD-MULT`) | `(0.0000, -1.7720, 0.0000)` | `(0, -1, 0)` | `[0.0, 0.0, 180.0]` |
| `IF-PORT` | `mod_1_core` *(Aft `PXL-T2`)* | `mod_4p1_truss_port_inboard` | `dockingPortLarge` <-> `truss-octo-docking-25` (`size2`) | `(-2.7030, 0.0000, +14.9080)` | `(-1, 0, 0)` | `[0.0, 0.0, 90.0]` |
| `IF-PORT-OUTBOARD` | `mod_4p1_truss_port_inboard` | `mod_4p2_truss_port_solar` | `truss-octo-docking-octo` (`octo`) | `(-16.0517, 0.0000, +14.9080)` | `(-1, 0, 0)` | `[0.0, 0.0, 90.0]` |
| `IF-STBD` | `mod_1_core` *(Aft `PXL-T2`)* | `mod_4s1_truss_stbd_inboard` | `dockingPortLarge` <-> `truss-octo-docking-25` (`size2`) | `(+2.7030, 0.0000, +14.9080)` | `(+1, 0, 0)` | `[0.0, 0.0, -90.0]` |
| `IF-STBD-OUTBOARD` | `mod_4s1_truss_stbd_inboard` | `mod_4s2_truss_stbd_solar` | `truss-octo-docking-octo` (`octo`) | `(+16.0517, 0.0000, +14.9080)` | `(+1, 0, 0)` | `[0.0, 0.0, -90.0]` |
| `IF-AFT` | `mod_1_core` | `mod_5_depot_spine` | `restock-docking-375-1` (`size3`) | `(0.0000, 0.0000, +17.2530)` | `(0, 0, +1)` | `[-90.0, 0.0, 0.0]` |
| `IF-DEPOT-LFO` | `mod_5_depot_spine` | `mod_6a_depot_lfo` | `restock-docking-375-1` (`size3`) | `(0.0000, +2.8610, +36.3810)` | `(0, +1, 0)` | `[0.0, 0.0, 0.0]` |
| `IF-DEPOT-LH2` | `mod_5_depot_spine` | `mod_6b_depot_lh2` | `restock-docking-375-1` (`size3`) | `(+2.4777, -1.4305, +36.3810)` | `(+0.8660, -0.5, 0)` | `[0.0, 0.0, -120.0]` |
| `IF-DEPOT-CH4` | `mod_5_depot_spine` | `mod_6c_depot_ch4` | `restock-docking-375-1` (`size3`) | `(-2.4777, -1.4305, +36.3810)` | `(-0.8660, -0.5, 0)` | `[0.0, 0.0, 120.0]` |

### Visiting Spacecraft Berths (All Rigid, Zero Robotics, Verified Unobstructed)

| Berth | Module | Port (`nodeType`) | World Position `(X, Y, Z)` [m] | Outward Normal | Assigned Ship & Verified Clearance |
|---|---|---|---|---|---|
| **`Helios 2` Primary** | `mod_2b_centrifuge_berth` | `dockingPort2` (`size1` = `mk4nose-docking`) | `(0.00, 0.00, -25.00)` | `-Z` | Full `3.75 m` vestibule: `Helios 2` (`33.6 m`, `37.4 m` span) extends `Z = -25.0..-58.6 m`; nose **`6.11 m`** ahead of `Pilgrim` ring, wings **`28.1 m`** clear of `Pilgrim` (`61.9 m` clear of truss), `360°` roll! |
| **`Athena 3` ERV** | `mod_3b_airlock_erv` | `dockingPort2` (`size1`) | `(0.00, -5.88, -2.03)` | `-Z` (Fore under-belly) | `Athena 3` (`10.15 m`, `3.61 m` dia): extends `Z = -2.03..-12.18 m` at `Y = -5.88 m` (**`+2.05 m`** below Hab, **`+4.95 m`** aft of `Pilgrim` ring, `0` submesh hits); Nadir `PPD-12` Cupola untouched! |
| **Crew Taxi / Backup** | `mod_3b_airlock_erv` | `dockingPort2` (`size1`) | `(+2.03, -5.88, 0.00)` | `+X` | `Helios 1` / secondary crew taxi berth (`+4.58 m` below Stbd Pantry barrel); `PPD-EVAC-U-8` on `-X` sits `+3.26 m` below Port Pantry. |
| **Pantry Resupply (`±X`)** | `mod_2lp` / `mod_2ls` | `dockingPortLarge` (`size2`) | `(±10.58, 0.00, 0.00)` | `±X` | Outer Snacks resupply / future logistics expansion (`+2.66 m` forward of deployed `TCS-Large`). |
| **Depot Axial Trunk** | `mod_5_depot_spine` | `restock-docking-375-1` (`size3`) | `(0.00, 0.00, +38.73)` | `+Z` | **Dead-center unobstructed `+Z` `3.75 m` Grande trunk** reserved for a future dockable orbital tug. |
| **Depot Arm A (LFO)** | `mod_6a_depot_lfo` | **Rigid 3-Size:** `Grande` (`+Y`) + `Sr.` (`+Z`) + `1.25 m` (`+X`) | Tip `(0.00, +15.40, +36.38)` | `+Y` / `+Z` / `+X` | Heavy LFO tankers (`26.57 m` tip chord to Arms B/C; `+8.67 m` aft of deployed `TCS-Large`). |
| **Depot Arm B (LH2 / `Odysseus`)** | `mod_6b_depot_lh2` | **Rigid 3-Size:** `Grande` (`120°`) + `Sr.` (`+Z`) + `1.25 m` (CW tan) | Tip `(+13.23, -7.64, +36.38)` | `120°` / `+Z` / CW tan | `Odysseus 1` (`12.6 m` dia, `35 m` long) docks on `+Z` `Sr.` @ `(+10.90, -6.29, +39.08)` (`+2.55 m` radial margin to central `+Z` Grande tug trunk, `>21 m` aft of truss). |
| **Depot Arm C (CH4+MP)** | `mod_6c_depot_ch4` | **Rigid 3-Size:** `Grande` (`240°`) + `Sr.` (`+Z`) + `1.25 m` (CW tan) | Tip `(-13.28, -7.66, +36.38)` | `240°` / `+Z` / CW tan | Methalox / MonoProp tugs & landers (`26.50–26.61 m` tip chord spacing). |

---

## 3. Key v2 Hardware Upgrades & Verified Part Node Offsets

| Part Name | Title | `node_stack_bottom` | `node_stack_top` | Stack Length | Dry Mass | FreeIva Status |
|---|---|---:|---:|---:|---:|---|
| `sspx-expandable-centrifuge-375-2` | **PXL-F 'Pilgrim' Centrifuge** (`10` crew, `18.03/20.04 m` ring) | `-2.7980` | `+4.7420` | `7.5400 m` | `11.250 t` | **Top & Bottom + 3 spokes (`requireDeploy=true`)** |
| `sspx-habitation-375-2` | **PXL-2 'Shelter'** (`6` crew, `SoilRec(6)`) | `-0.9730` | `+0.9730` | `1.9460 m` | `3.750 t` | **Top & Bottom + EVA** |
| `sspx-habitation-375-3` | **PXL-3 'Asylum' Storm Cellar** (`6` crew, `1,500 MP` B9, `750 EC`) | `-0.9730` | `+0.9730` | `1.9460 m` | `4.588 t` | **Top & Bottom (replaces `FL-T9000`!)** |
| `sspx-lab-375-1` | **PXL-2 'Fate' Deep-Space Lab** (`3` crew, `1,500` Data / `500` Sci) | `-0.9730` | `+0.9730` | `1.9460 m` | `4.125 t` | **Top & Bottom + `-Z` EVA** |
| `sspx-cupola-375-1` | **PXL-9 'Vista' Astrogation Dome** (`4` crew, `20 kNm`, `500 EC`) | `-0.5220` | `+0.9660` | `1.4880 m` | `2.525 t` | **Bottom hatch only (Zenith end-cap dome!)** |
| `sspx-hub-25-1` | **PPD-MULT 6-Way Hub** (`±1.482` all 6 faces) | `-1.4820` | `+1.4820` | `2.9640 m` | `3.000 t` | **All 6 faces passable!** |
| `sspx-adapter-25-375-2` | **PXL-PPD Flat Adapter** (`3.75->2.5m`) | `-0.1440` | `+0.2760` | `0.4200 m` | `0.360 t` | **Passthrough (`top/bottom`)** |
| `sspx-adapter-125-25-1` | **PPD-PAS Flat Adapter** (`2.5->1.25m`) | `-0.0840` | `+0.1840` | `0.2680 m` | `0.100 t` | **Passthrough (`top/bottom`)** |
| `sspx-tube-25-3` | **PPD-A3 Crew Tube** (`2.5m` Nadir spacer) | `-0.4860` | `+0.4860` | `0.9720 m` | `0.400 t` | **Top & Bottom** |
| `sspx-attach-125-1` | **PAS-AR Radial Saddle** (`1.25m` Depot tangent berth) | `attach=+0.026` | `+0.3020` | `0.2760 m` | `0.090 t` | External unpressurized depot collar |
| `trussAdapter` / `trussPiece3x` | Modular Girder Adapter / XL (`0.65 m` open zenith mast) | `-0.4108` / `-1.4752` | `+0.6494` / `+1.4752` | `1.060 / 2.950 m` | `0.250 / 0.375 t` | External comms mast above `Vista` |

---

## 4. Launch Manifest (`15` Flights: `8×` Heavy Rockets + `7×` Reusable `Helios 2` Bay Flights)

Verified `Helios 2` Mk4 Cargo Bay Clear Envelope (`CRG-120` + `CRG-240`): **`14.96 m` L × `6.00 m` W × `3.80 m` H**, **`40+ t` LKO cap** (`$10.3k` fuel/sortie). Because **`PXL-2 'Fate'` & `PXL-9 'Vista'` measure `4.037 m` outer diameter (`> 3.80 m` bay height)**, `Mod 3A` is **honestly assigned to `Kronos 1`** (`57 t` cap), giving **`8` Hero Rocket flights + `7` reusable `Helios 2` bay flights**.

**20-Year ECLSS Sizing (`12` Kerbals @ `80%` Soil Recycling = `7.2` net Snacks/day):**
- **Total Snacks Capacity:** **`63,750` Snacks** (`30,000` `2LP` + `30,000` `2LS` + `3,750` `3B` `PPD-CRG-3`) = **`8,854` Kerbin days = `20.78` Kerbin years** (`+0.78` yr margin over `20` yr with **zero** `snackTin4500` FreeIva blocker!).
- **Total Soil Recycling Throughput:** **`43` crew = `129.0 Soil/day`** (`Hostel` 12 + `R4NCH-3R` 3 @ 130% + `Mod 2A Asylum` 6 + `Pilgrim` 10 + `Shelter` 6 + `Mod 2B Asylum` 6 -> **`3.58×` margin** over `36.0 Soil/day`!).

| Launch | Module File (`docs/blueprints/bas/`) | Studio ID | Launcher (Cap) | Parts | Mass (Dry / Wet) | Role & Verified Envelope |
|---:|---|---|---|---:|---:|---|
| 1 | `mod_1_core.json` | `bas_mod_1_core` | **Kronos 1** (`57 t`) | `37` | `23.90 / 24.70 t` | Unified 6-Way FreeIva Core Hub + `Harbour` + Aft `±X` Truss Anchor (`+14.91 m`), `70 kNm`, `25.5k EC` |
| 2 | `mod_2a_hab_eclss.json` | `bas_mod_2a_hab_eclss` | **Kronos 1** (`57 t`, unflared `5 m`) | `16` | `20.45 / 26.45 t` | `21`-Crew `100% FreeIva` Hab (`Hostel` + `R4NCH-3R` + `Asylum` `1,500 MP`) |
| 3 | `mod_2lp_snacks_port.json` | `bas_mod_2lp_snacks_port` | **`Helios 2` Bay** (`40 t`) | `15` | `9.19 / 39.59 t` | `2.5 m` (`8.81×4.18×2.83 m`): Port `30k`-Snack Pantry -> Core Hub `IF-ECLSS-PORT` |
| 4 | `mod_2ls_snacks_stbd.json` | `bas_mod_2ls_snacks_stbd` | **`Helios 2` Bay** (`40 t`) | `15` | `9.19 / 39.59 t` | `2.5 m` (`8.81×4.18×2.83 m`): Stbd `30k`-Snack Pantry -> Core Hub `IF-ECLSS-STBD` |
| 5 | `mod_2b_centrifuge_berth.json` | `bas_mod_2b_centrifuge_berth` | **Kronos 1** (`57 t`, `5.8 m` flare) | `22` | `22.08 / 28.08 t` | `PXL-F 'Pilgrim'` (`10` crew) + Full `3.75 m` Vestibule (`Shelter` + `Asylum` `1.5k MP`) + `Helios 2` Berth |
| 6 | `mod_3a_science_comms.json` | `bas_mod_3a_science_comms` | **Kronos 1** (`57 t`) | `39` | `12.06 / 12.86 t` | `3.75 m` `PXL-2 'Fate'` Lab + `PXL-9 'Vista'` Dome + `Oculus` + `SENTINEL` + `RA-100` (no Tarsier) |
| 7 | `mod_3b_airlock_erv.json` | `bas_mod_3b_airlock_erv` | **`Helios 2` Bay** (`40 t`) | `21` | `7.82 / 11.61 t` | `2.5 m` (`6.93×5.45×3.57 m`): `PPD-A3` + `PPD-MULT` + Nadir Cupola + `EVAC-U-8` + `Athena 3` ERV |
| 8 | `mod_4p1_truss_port_inboard.json` | `bas_mod_4p1_truss_port_inboard` | **`Helios 2` Bay** (`40 t`) | `22` | `6.36 / 9.36 t` | `2.5 m` (`13.38×3.33×2.57 m`): Port P1 Thermal (`1,500 kW` Rad), `25.8k EC`, `55 kNm` CMG |
| 9 | `mod_4s1_truss_stbd_inboard.json` | `bas_mod_4s1_truss_stbd_inboard` | **`Helios 2` Bay** (`40 t`) | `22` | `6.36 / 9.36 t` | `2.5 m` (`13.38×3.33×2.57 m`): Stbd S1 Thermal (`1,500 kW` Rad), `25.8k EC`, `55 kNm` CMG |
| 10 | `mod_4p2_truss_port_solar.json` | `bas_mod_4p2_truss_port_solar` | **`Helios 2` Bay** (`40 t`) | `17` | `3.74 / 3.90 t` | `2.5 m` (`10.96×5.61×2.60 m`): Port P4 SARJ + `4× OKEB-45` (`500 EC/s`) Solar Truss |
| 11 | `mod_4s2_truss_stbd_solar.json` | `bas_mod_4s2_truss_stbd_solar` | **`Helios 2` Bay** (`40 t`) | `17` | `3.74 / 3.90 t` | `2.5 m` (`10.96×5.61×2.60 m`): Stbd S4 SARJ + `4× OKEB-45` (`500 EC/s`) Solar Truss |
| 12 | `mod_5_depot_spine.json` | `bas_mod_5_depot_spine` | **Kronos 1** (dry) / **Titan 2** (50% wet) | `26` | `30.36 / 180.96 t` | `3.75 m` `15 m` LFO Spine (`144 t` cap) + `1,650 MP` + 3-Way `90°` Hub + Unobstructed `+Z` Grande |
| 13 | `mod_6a_depot_lfo.json` | `bas_mod_6a_depot_lfo` | **Titan 2** (wet) / **Kronos 1** (dry) | `19` | `16.22 / 124.22 t` | Arm A (`0°/+Y`): `108 t` LFO + **Rigid `Grande` / `Sr.` / `1.25 m`** |
| 14 | `mod_6b_depot_lh2.json` | `bas_mod_6b_depot_lh2` | **Kronos 1** (`57 t`, **100% WET**) | `20` | `6.26 / 28.45 t` | Arm B (`120°`): `144k LH2 + 2.4k Ox` (`7.20 EC/s` ZBO) + **Rigid `Grande` / `Sr.` (`Odysseus`) / `1.25 m`** |
| 15 | `mod_6c_depot_ch4.json` | `bas_mod_6c_depot_ch4` | **Titan 2** (wet) / **Kronos 1** (60% wet) | `22` | `12.69 / 83.58 t` | Arm C (`240°`): `56.25k CH4 + 6.75k Ox + 3,300 MP` (`1.13 EC/s` ZBO) + **Rigid `Grande` / `Sr.` / `1.25 m`** |
| **Total** | **`bas_assembled.json`** | `bas_assembled` | **`8` Rockets + `7` `Helios 2` Flights** | **`330`** | **`190.44 / 626.63 t`** | **`58` Seats · `100% FreeIva` · `63,750` Snacks (`20.8 yr`) · `1,000 EC/s` · `3,000 kW` · `352 t` Depot** |
