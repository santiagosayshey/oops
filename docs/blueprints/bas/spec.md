# B.A.S. — 3.75 m Modular Orbital Station Architecture & Docking Interface Contract

> **Program Designation:** `OOPS-BAS-01` (Suggested Names: **Aegis Orbital Complex**, **Olympus Station**, **Helios Gateway**, **Valkyrie Yard**, **Hestia 2 / Hestia Prime**)
> **Baseline Orbit:** `200 × 200 km` Equatorial LKO (`0.0°` inc — zero plane-change rendezvous for `Helios 2`, `Athena 3`, `Kronos 1`, `Titan 2`, and `Odysseus 1`)
> **Tech Compliance:** **100% UNLOCKED** (`94/145` nodes in OOPS career save @ `Y33 D176`) | **0 `.mu` mesh fallbacks**

---

## 1. Global Coordinate Frame & Assembly Convention

- **Blueprint Mode:** `"mode": "vab"` (Three.js Right-Handed: `+Y` = Zenith / Up, `-Y` = Nadir / Kerbin-facing, `+X` = Starboard, `-X` = Port, `+Z` = Aft / Propellant Depot, `-Z` = Fore / Habitation & `Helios 2` Terminal).
- **Standalone Module Convention (Mandatory for ALL `mod_*.json`):**
  - Every standalone `mod_*.json` is built **upright vertically along local `+Y`** (representing its real VAB launch stack on `Kronos 1` / `Atlas 2` / `Titan 2`).
  - Every **child module** places its **root mating docking port at the bottom (`Y = 0.0000`)**, inverted (`rot3d_deg = [0.0, 0.0, 180.0]`) so its `node_stack_top` docking ring face sits at exact local **`(0.0000, 0.0000, 0.0000)`** pointing **`-Y`**.
  - Every part entry MUST use `"count": 1` (no implicit `mirror_x` expansion) with explicit `pos3d` and `rot3d_deg` generated via `docs/blueprints/bas/bas_math.py`.
  - Every module JSON MUST include `"id": "bas_mod_<name>"` (matching its symlink `docs/blueprints/bas_mod_<name>.json -> bas/mod_<name>.json` so Mission Control V5 `/studio` lists it natively) AND a top-level `"docking_contract"` object documenting its mating port and any exposed child ports.

### Exact `unity_euler_to_three_quat` Basis Reference (Verified by `verify_transforms.py`)

| Target World Direction (Local `+Y` maps to) | `rot3d_deg` | Local `+X` maps to | Local `+Z` maps to |
|---|---|---|---|
| `+Y` (Zenith / Up / Depot Arm A `0°`) | `[0.0, 0.0, 0.0]` | `(+1, 0, 0)` | `(0, 0, +1)` |
| `-Y` (Nadir / Down / Inverted Port) | `[0.0, 0.0, 180.0]` | `(-1, 0, 0)` | `(0, 0, +1)` |
| `+X` (Starboard Truss) | `[0.0, 0.0, -90.0]` | `(0, -1, 0)` | `(0, 0, +1)` |
| `-X` (Port Truss) | `[0.0, 0.0, 90.0]` | `(0, +1, 0)` | `(0, 0, +1)` |
| `+Z` (Aft / Core Spine / Depot Spine) | `[-90.0, 0.0, 0.0]` | `(+1, 0, 0)` | `(0, -1, 0)` |
| `-Z` (Fore / Habitation & `Helios 2`) | `[90.0, 0.0, 0.0]` | `(+1, 0, 0)` | `(0, +1, 0)` |
| Depot Arm B (`120°`, `+X/-Y`, `90°` to `+Z`) | `[0.0, 0.0, -120.0]` | `(-0.5, -0.866, 0)` | `(0, 0, +1)` |
| Depot Arm C (`240°`, `-X/-Y`, `90°` to `+Z`) | `[0.0, 0.0, 120.0]` | `(-0.5, +0.866, 0)` | `(0, 0, +1)` |

---

## 2. Master Docking Interface Contract (All 10 Module-to-Module Interfaces)

`Mod 1 (bas_mod_1_core)` is placed in the assembled station with `PXL-T1` center (`local Y = 4.2810 m`) at world **`(0.0000, 0.0000, 0.0000)`** and rotation **`[-90.0, 0.0, 0.0]`** (so local `Y` maps to world `Z = Y - 4.2810`, local `-Z` maps to world `+Y`, local `+Z` maps to world `-Y`, local `+X` maps to world `+X`).

| Interface ID | Parent Module | Child Module | Port Part & `nodeType` | World Mate Face `(X, Y, Z)` [m] | Outward Normal | Child World `rot3d_deg` |
|---|---|---|---|---|---|---|
| `IF-FORE` | `mod_1_core` | `mod_2a_hab_eclss` | `restock-docking-375-1` (`size3`) | `(0.0000, 0.0000, -4.2810)` | `(0, 0, -1)` | `[90.0, 0.0, 0.0]` |
| `IF-HAB-FORE` | `mod_2a_hab_eclss` | `mod_2b_centrifuge_berth` | `restock-docking-375-1` (`size3`) | `(0.0000, 0.0000, -18.0980)` | `(0, 0, -1)` | `[90.0, 0.0, 0.0]` |
| `IF-ECLSS-PORT` | `mod_2a_hab_eclss` | `mod_2lp_snacks_port` | `dockingPortLarge` (`size2`, `Helios 2` bay fit) | `(-2.7030, 0.0000, -14.3950)` | `(-1, 0, 0)` | `[0.0, 0.0, 90.0]` |
| `IF-ECLSS-STBD` | `mod_2a_hab_eclss` | `mod_2ls_snacks_stbd` | `dockingPortLarge` (`size2`, `Helios 2` bay fit) | `(+2.7030, 0.0000, -14.3950)` | `(+1, 0, 0)` | `[0.0, 0.0, -90.0]` |
| `IF-ZENITH` | `mod_1_core` | `mod_3a_science_comms` | `dockingPortLarge` (`size2`, `Helios 2` bay fit) | `(0.0000, +2.7030, -2.0000)` | `(0, +1, 0)` | `[0.0, 0.0, 0.0]` |
| `IF-NADIR` | `mod_1_core` | `mod_3b_airlock_erv` | `dockingPortLarge` (`size2`, `Helios 2` bay fit) | `(0.0000, -2.7030, -2.0000)` | `(0, -1, 0)` | `[0.0, 0.0, 180.0]` |
| `IF-PORT` | `mod_1_core` | `mod_4p1_truss_port_inboard` | `dockingPortLarge` <-> `truss-octo-docking-25` (`size2`) | `(-2.7030, 0.0000, +2.0000)` | `(-1, 0, 0)` | `[0.0, 0.0, 90.0]` |
| `IF-PORT-OUTBOARD` | `mod_4p1_truss_port_inboard` | `mod_4p2_truss_port_solar` | `truss-octo-docking-octo` (`octo`) | `(-16.0520, 0.0000, +2.0000)` | `(-1, 0, 0)` | `[0.0, 0.0, 90.0]` |
| `IF-STBD` | `mod_1_core` | `mod_4s1_truss_stbd_inboard` | `dockingPortLarge` <-> `truss-octo-docking-25` (`size2`) | `(+2.7030, 0.0000, +2.0000)` | `(+1, 0, 0)` | `[0.0, 0.0, -90.0]` |
| `IF-STBD-OUTBOARD` | `mod_4s1_truss_stbd_inboard` | `mod_4s2_truss_stbd_solar` | `truss-octo-docking-octo` (`octo`) | `(+16.0520, 0.0000, +2.0000)` | `(+1, 0, 0)` | `[0.0, 0.0, -90.0]` |
| `IF-AFT` | `mod_1_core` | `mod_5_depot_spine` | `restock-docking-375-1` (`size3`) | `(0.0000, 0.0000, +8.4450)` | `(0, 0, +1)` | `[-90.0, 0.0, 0.0]` |
| `IF-DEPOT-LFO` | `mod_5_depot_spine` | `mod_6a_depot_lfo` | `restock-docking-375-1` (`size3`) | `(0.0000, +2.8610, +27.5730)` | `(0, +1, 0)` | `[0.0, 0.0, 0.0]` |
| `IF-DEPOT-LH2` | `mod_5_depot_spine` | `mod_6b_depot_lh2` | `restock-docking-375-1` (`size3`) | `(+2.4777, -1.4305, +27.5730)` | `(+0.8660, -0.5, 0)` | `[0.0, 0.0, -120.0]` |
| `IF-DEPOT-CH4` | `mod_5_depot_spine` | `mod_6c_depot_ch4` | `restock-docking-375-1` (`size3`) | `(-2.4777, -1.4305, +27.5730)` | `(-0.8660, -0.5, 0)` | `[0.0, 0.0, 120.0]` |

### Visiting Spacecraft Berths (All Unobstructed External Ports)

| Berth | Module | Port (`nodeType`) | World Position `(X, Y, Z)` [m] | Outward Normal | Assigned Ship & Verified Clearance |
|---|---|---|---|---|---|
| **`Helios 2` Primary** | `mod_2b_centrifuge_berth` | `dockingPort2` (`size1` = `mk4nose-docking`) | `(0.00, 0.00, -39.40)` | `-Z` | `Helios 2` (`33.1 m` long, `34–37 m` span): extends `Z = -39.4..-72.5 m`; wings at `Z = -65.4 m` (**`37.7 m` clear of centrifuge, `67.4 m` clear of solar truss**), `360°` roll clearance! |
| **`Athena 3` ERV** | `mod_3b_airlock_erv` | `dockingPort2` (`size1`) | `(0.00, -5.84, -4.03)` | `-Z` (Fore under-belly) | `Athena 3` (`10.15 m` long, `3.6 m` dia): extends `Z = -4.0..-14.2 m` at `Y = -5.84 m` (`+2.0 m` below Hab hull, `+6.2 m` aft of Centrifuge ring); `PPD-12 Cupola` occupies `-Y` Nadir with pure Kerbin view! |
| **Crew Taxi / Backup** | `mod_3b_airlock_erv` | `dockingPort2` (`size1`) | `(+2.03, -5.84, -2.00)` | `+X` | `Helios 1` / secondary crew taxi berth; `PPD-EVAC-U-8` on `-X` also exposes an EVA/size1 collar. |
| **Depot LFO Berth** | `mod_6a_depot_lfo` | `dockingPortLarge` (`size2`) + side `size1` | `(0.00, +17.51, +27.57)` | `+Y` | Heavy LFO tankers (`29.1 m` chord spacing to adjacent depot arms; `25.6 m` aft of Solar Truss). |
| **Depot LH2 (`Odysseus`)** | `mod_6b_depot_lh2` | `dockingPortLarge` (`size2`) + side `size1` | `(+15.05, -8.69, +27.57)` | `120°` (`+X/-Y`) | `Odysseus 1` (`12.6 m` dia, `35 m` long) docks nose-in or `Sr.` radial; `>13 m` clear of neighboring arms, `25.6 m` aft of truss. |
| **Depot Methalox/MP** | `mod_6c_depot_ch4` | `dockingPortLarge` (`size2`) + side `size1` | `(-15.10, -8.72, +27.57)` | `240°` (`-X/-Y`) | Methalox / Monoprop tugs & tankers (`29.1 m` tip-to-tip chord spacing). |
| **Depot Axial Trunk** | `mod_5_depot_spine` | `restock-docking-375-1` (`size3`) | `(0.00, 0.00, +29.92)` | `+Z` | Giant axial refueling tankers or future `3.75 m` shipyard expansion. |

---

## 3. Exact Verified Part Node Offsets (No Guessing Permitted)

| Part Name | Title | `node_stack_bottom` | `node_stack_top` | Stack Length | Dry Mass |
|---|---|---:|---:|---:|---:|
| `restock-docking-375-1` | Clamp-O-Tron 'Grande' (`3.75m`) | `-0.1270` | `+0.2530` | `0.3800 m` | `0.450 t` |
| `dockingPortLarge` | Clamp-O-Tron Sr. (`2.5m`) | `0.0000` | `+0.2900` | `0.2900 m` | `0.200 t` |
| `dockingPort2` | Clamp-O-Tron (`1.25m`) | `0.0000` | `+0.2829` | `0.2829 m` | `0.050 t` |
| `truss-octo-docking-25` | Octo-Girder Heavy Docking (`size2`) | `-0.2589` | `+0.4274` | `0.6863 m` | `0.300 t` |
| `truss-octo-docking-octo` | Octo-Girder Octagonal Docking | `-0.0700` | `+0.1172` | `0.1872 m` | `0.200 t` |
| `sspx-tube-375-1` | PXL-T1 Pressurized Crew Tube | `-3.9010` | `+3.9010` | `7.8020 m` | `7.200 t` |
| `sspx-tube-375-2` | PXL-T2 Pressurized Crew Tube | `-1.9650` | `+1.9650` | `3.9300 m` | `3.600 t` |
| `sspx-attach-375-1` | PXL-AR Radial Attach (`r_orig=1.504`, `r_top=2.481`) | `attach=+0.371` | `+0.9770` | `0.6060 m` | `1.200 t` |
| `sspx-attach-25-1` | PPD-AR Radial Attach (`r_orig=1.827`, `r_top=2.413`) | `attach=+0.048` | `+0.5860` | `0.5380 m` | `0.400 t` |
| `sspx-core-375-1` | PXL-10 'Harbour' Control (`5` crew, `40 kNm`) | `-0.9730` | `+0.9730` | `1.9460 m` | `3.772 t` |
| `sspx-habitation-375-1` | PXL-1 'Hostel' Hab (`12` crew, `SoilRec(12)`) | `-1.9440` | `+1.9440` | `3.8880 m` | `7.500 t` |
| `sspx-greenhouse-375-1` | PXL-R4NCH-3R Hydroponics (`3` crew, `130%` ECLSS) | `-0.9730` | `+0.9730` | `1.9460 m` | `6.375 t` |
| `sspx-lab-375-1` | PXL-2 'Fate' Lab (`3` crew, Lab) | `-0.9730` | `+0.9730` | `1.9460 m` | `4.125 t` |
| `sspx-expandable-centrifuge-375-1` | PXL-E 'Mercury' (`14` crew, `24.28 m` ring) | `-6.6700` | `+4.0140` | `10.6840 m` | `15.750 t` |
| `sspx-adapter-25-375-1` | PXL-2A Conical Adapter (`3.75->2.5m`) | `-0.1360` | `+0.8130` | `0.9490 m` | `0.750 t` |
| `sspx-adapter-25-375-2` | PXL-PPD Flat Adapter (`3.75->2.5m`) | `-0.1440` | `+0.2760` | `0.4200 m` | `0.360 t` |
| `sspx-observation-25-1` | PPD-24 'Panorama' (`4` crew) | `-1.3740` | `+1.3740` | `2.7480 m` | `2.500 t` |
| `sspx-tube-25-1` | PPD-A1 Crew Tube (`2.5m`) | `-1.9440` | `+1.9440` | `3.8880 m` | `1.600 t` |
| `sspx-adapter-125-25-2` | PPD-PAS Adapter (`2.5->1.25m`) | `-0.0841` | `+0.9100` | `0.9941 m` | `0.320 t` |
| `sspx-adapter-125-25-1` | PPD-PAS Flat Adapter (`2.5->1.25m`) | `-0.0840` | `+0.1840` | `0.2680 m` | `0.100 t` |
| `sspx-hub-25-1` | PPD-MULT 6-Way Hub (`±1.482` all 6 faces) | `-1.4820` | `+1.4820` | `2.9640 m` | `3.000 t` |
| `sspx-airlock-25-1` | PPD-EVAC-U-8 Airlock (`2` crew, `size1`) | `-0.7590` | `None` | `1.9740 m` | `1.250 t` |
| `cupola` | PPD-12 Cupola (`1` crew, `9 kNm`) | `-0.4000` | `+0.8300` | `1.2300 m` | `0.940 t` |
| `sspx-cargo-container-25-3` | PPD-CRG-3 Logistics (`3,750` Snacks/Cargo) | `-0.4930` | `+0.4930` | `0.9860 m` | `1.000 t` |
| `Large_Crewed_Lab` | MPL-LG-2 Science Lab (`2` crew) | `-1.8310` | `+1.8250` | `3.6560 m` | `3.500 t` |
| `snackTin4500` | S-4500 Snack Tin (`2,250` Snacks / `2,250` Soil) | `-0.9675` | `+0.9675` | `1.9350 m` | `0.450 t` |
| `restock-drone-core-375-1` | RC-XL001 RGU (`30 kNm`, `5,000 EC`) | `-0.1960` | `+0.2370` | `0.4330 m` | `0.850 t` |
| `restock-battery-375-1` | Z-10K Battery (`10,000 EC`) | `-0.2270` | `+0.2030` | `0.4300 m` | `0.500 t` |
| `service-tank-375` | FL-T9000 Service Tank (`240 MP`) | `-0.4518` | `+0.4732` | `0.9250 m` | `0.750 t` |
| `restock-fuel-tank-rcs-375-1` | FL-S1 RCS Tank (`1,650 MP`) | `-0.4800` | `+0.4800` | `0.9600 m` | `0.880 t` |
| `probeStackLarge` | RC-L01 RGU (`1.5 kNm`, `4,000 EC`) | `-0.1900` | `+0.1900` | `0.3800 m` | `0.500 t` |
| `battery-25` | B-12K Battery (`12,000 EC`) | `-0.3865` | `+0.3652` | `0.7517 m` | `0.600 t` |
| `asasmodule1-2` | Large Reaction Wheel (`30 kNm`) | `-0.2500` | `+0.2500` | `0.5000 m` | `0.200 t` |
| `RCSTank1-2` | FL-R750 RCS Tank (`750 MP`) | `-0.5000` | `+0.5000` | `1.0000 m` | `0.400 t` |
| `truss-octo-drone-01` | Octo-Girder Guidance (`25 kNm`, `1,750 EC`) | `-0.2431` | `+0.3020` | `0.5451 m` | `0.650 t` |
| `truss-octo-adapter-01` | Octo-Girder Adapter (`2.5m<->octo`) | `-0.3661` | `+0.3474` | `0.7135 m` | `0.080 t` |
| `truss-octo-01` | Octo-Girder Modular Truss XL (`7.50m`) | `-3.7500` | `+3.7500` | `7.5000 m` | `0.450 t` |
| `truss-octo-02` | Octo-Girder Modular Truss (`3.75m`) | `-1.8760` | `+1.8780` | `3.7540 m` | `0.225 t` |
| `truss-octo-hub-01` | Octo-Girder Modular Hub (`±1.2709`) | `-1.2709` | `+1.2709` | `2.5418 m` | `0.500 t` |
| `Size3LargeTank` | Kerbodyne S3-14400 (`6,480 LF / 7,920 Ox`) | `-3.7400` | `+3.7400` | `7.4800 m` | `9.000 t` |
| `Size3MediumTank` | Kerbodyne S3-7200 (`3,240 LF / 3,960 Ox`) | `-1.9370` | `+1.9310` | `3.8680 m` | `4.500 t` |
| `hydrogen-375-2` | H375-72 Cryo (`vol=7,200`: `54k LH2` / `36k+2.4k LH2O` / `36k LM` / `13.5k+4.5k LMOx`) | `-1.8670` | `+1.8730` | `3.7400 m` | `0.765 t` |
| `hydrogen-375-3` | H375-36 Cryo (`vol=3,600`: half of H375-72) | `-0.9380` | `+0.9380` | `1.8760 m` | `0.383 t` |
| `restock-adapter-hollow-25-375-1` | Kerbodyne ADTP-2-3A (`3.75->2.5m` structural) | `-1.1000` | `+1.1502` | `2.2502 m` | `0.500 t` |

---

## 4. Launch Manifest, Launcher Caps & Budget Summary (Hybrid Heavy-Rocket + `Helios 2` Shuttle Fleet)

Verified `Helios 2` Mk4 Cargo Bay Clear Envelope (`CRG-120` + `CRG-240` `.mu` `CargoInternal` / `CargoDoor`): **`14.96 m` long × `6.00 m` wide door opening × `3.80 m` tall**, **`40+ t` LKO cap** (`$10.3k` net fuel per reusable sortie!). **`8` of `15` assembly launches fly reusably inside `Helios 2`**, while **`7` Hero `3.75 m` launches** fly on `Kronos 1` / `Titan 2`.

**20-Year ECLSS Sizing (`12` Kerbals @ `80%` Soil Recycling = `0.60` net Snacks/Kerbal-day = `7.2` Snacks/day):**
- **Total Snacks Capacity:** **`66,000` Snacks** (`30,000` Port Pantry + `30,000` Stbd Pantry + `2,250` `S-4500` + `3,750` `PPD-CRG-3`) = **`9,167` Kerbin days = `21.5` Kerbin years** without resupply (`+1.5` years margin over `20`-year / `8,520`-day requirement!).
- **Total Soil Recycling Throughput:** **`29` Kerbals = `87.0 Soil/day`** (`PXL-1` 12 + `PXL-R4NCH-3R` 3 @ 130% + `PXL-E` 14 -> `2.4×` margin over `36.0 Soil/day`!).

| Launch | Module File (`docs/blueprints/bas/`) | Studio ID | Launcher (Cap) | Launch Mass (Dry / Wet) | Stowed Envelope & Role |
|---:|---|---|---|---|---|
| 1 | `mod_1_core.json` | `bas_mod_1_core` | **Kronos 1** (`57 t`) | `~19.5 t` / `~20.8 t` | `3.75 m` Hero Command Core, 6-Way Spine (`±Z` Grande, `±X/±Y` Sr.), `70 kNm` RW, `25k EC` |
| 2 | `mod_2a_hab_eclss.json` | `bas_mod_2a_hab_eclss` | **Kronos 1** (`57 t`) | `~22.1 t` / `~25.4 t` | `3.75 m` Hero `12`-Crew `PXL-1` Hab + `PXL-R4NCH-3R` `80%` ECLSS + `S-4500` + Pantry Hub |
| 3 | `mod_2lp_snacks_port.json` | `bas_mod_2lp_snacks_port` | **`Helios 2` Bay** (`40 t`) / **Kronos 1** | `~9.2 t` / `~39.6 t` | `2.5 m` (`8.8 × 3.2 × 3.2 m`): Port `30,000`-Snack Logistics Pantry Silo (`2× PPD-CRG-1`) |
| 4 | `mod_2ls_snacks_stbd.json` | `bas_mod_2ls_snacks_stbd` | **`Helios 2` Bay** (`40 t`) / **Kronos 1** | `~9.2 t` / `~39.6 t` | `2.5 m` (`8.8 × 3.2 × 3.2 m`): Stbd `30,000`-Snack Logistics Pantry Silo (`2× PPD-CRG-1`) |
| 5 | `mod_2b_centrifuge_berth.json` | `bas_mod_2b_centrifuge_berth` | **Kronos 1** (`57 t`) | `~22.5 t` / `~25.5 t` | `3.75 m` Hero `14`-Crew `PXL-E` Centrifuge + `PPD-24` + **`Helios 2` Berth** |
| 6 | `mod_3a_science_comms.json` | `bas_mod_3a_science_comms` | **`Helios 2` Bay** (`40 t`) | `~6.8 t` / `~9.8 t` | `2.5 m` (`12.2 × 4.1 × 3.1 m`): `MPL-LG-2` Lab, `Oculus` Telescope, `RA-100` Comms Mast |
| 7 | `mod_3b_airlock_erv.json` | `bas_mod_3b_airlock_erv` | **`Helios 2` Bay** (`40 t`) | `~7.0 t` / `~10.8 t` | `2.5 m` (`6.0 × 5.4 × 3.6 m`): `PPD-MULT`, `EVAC-U-8` Airlock, Nadir `PPD-12` Cupola, **`Athena 3` ERV** |
| 8 | `mod_4p1_truss_port_inboard.json` | `bas_mod_4p1_truss_port_inboard` | **`Helios 2` Bay** (`40 t`) | `~6.3 t` / `~9.3 t` | `2.5 m` (`13.4 × 3.6 × 2.6 m`): Port P1 Thermal (`1,500 kW` Rad), `24k EC`, `55 kNm` CMG |
| 9 | `mod_4s1_truss_stbd_inboard.json` | `bas_mod_4s1_truss_stbd_inboard` | **`Helios 2` Bay** (`40 t`) | `~6.3 t` / `~9.3 t` | `2.5 m` (`13.4 × 3.6 × 2.6 m`): Stbd S1 Thermal (`1,500 kW` Rad), `24k EC`, `55 kNm` CMG |
| 10 | `mod_4p2_truss_port_solar.json` | `bas_mod_4p2_truss_port_solar` | **`Helios 2` Bay** (`40 t`) | `~3.8 t` / `~4.0 t` | `2.5 m` (`11.0 × 5.5 × 2.5 m`): Port P4 SARJ + `4× OKEB-45` (`500 EC/s`) Solar Truss |
| 11 | `mod_4s2_truss_stbd_solar.json` | `bas_mod_4s2_truss_stbd_solar` | **`Helios 2` Bay** (`40 t`) | `~3.8 t` / `~4.0 t` | `2.5 m` (`11.0 × 5.5 × 2.5 m`): Stbd S4 SARJ + `4× OKEB-45` (`500 EC/s`) Solar Truss |
| 12 | `mod_5_depot_spine.json` | `bas_mod_5_depot_spine` | **Kronos 1** (dry) / **Titan 2** (50% wet) | `~29.6 t` / `~36.2 t` (dry LFO) | `3.75 m` Hero `15 m` Central LFO Spine (`144 t` cap) + `1,650 MP` + **3-Way `90°` Hub** |
| 13 | `mod_6a_depot_lfo.json` | `bas_mod_6a_depot_lfo` | **Kronos 1** (dry) / **Titan 2** (100% wet) | `~15.9 t` dry / `~123.9 t` wet | `3.75 m` Hero **Arm A (`0°/+Y`)**: `9,720 LF / 11,880 Ox` (`108 t`), `Sr.` + `1.25m` |
| 14 | `mod_6b_depot_lh2.json` | `bas_mod_6b_depot_lh2` | **Kronos 1** (`57 t`, **100% WET!**) | `~5.2 t` dry / `~27.4 t` wet | `3.75 m` Hero **Arm B (`120°`)**: `144k LH2 + 2.4k Ox` (`7.2 EC/s` ZBO), `Odysseus` Berth |
| 15 | `mod_6c_depot_ch4.json` | `bas_mod_6c_depot_ch4` | **Titan 2** (`150 t`, **100% WET!**) / **Kronos 1** (65% wet) | `~7.0 t` dry / `~77.9 t` wet | `3.75 m` Hero **Arm C (`240°`)**: `56.25k CH4 + 6.75k Ox + 3,300 MP` (`1.13 EC/s` ZBO) |

---

## 5. Subagent Ownership & Verification Gates

Every specialist subagent MUST:
1. Build its assigned `docs/blueprints/bas/mod_*.json` file(s) using `docs/blueprints/bas/bas_math.py` (`make_part_entry`, exact node offsets from Section 3, `count: 1`, `mode: "vab"`).
2. Create symlinks `docs/blueprints/bas_mod_<name>.json -> bas/mod_<name>.json` so `/studio` discovers them natively.
3. Verify EVERY produced blueprint passes ALL 3 gates:
   - `.venv/bin/python tools/mu_parser.py --test-draft docs/blueprints/bas/mod_<name>.json` -> **`0` fallbacks**
   - `.venv/bin/python tools/studio_server.py --inspect-draft bas_mod_<name>` -> clean assembly & metrics
   - `verify_module_unlocked_and_meshes()` from `bas_math.py` -> **0 locked parts, 0 fallbacks**
4. Include a `"docking_contract"` dict at the top level of each JSON with `"parent_interface"`, `"child_mate_local_pos": [0, 0, 0]`, `"child_mate_local_dir": [0, -1, 0]`, and `"exposed_interfaces"` (if any) so `stitch_station.py` verifies `<= 0.001 m` interface error!
