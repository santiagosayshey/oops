# `Olympus` Orbital Station — Master Modular Assembly Plan

Authoritative **14-flight** orbital construction plan for the expanded 4-arm **`Olympus Station`** (`SPH/Olympus Station.craft`, `280` parts, `812.15 t` wet / `249.53 t` dry, `99` base seats / `113` deployed, `17` self-docking modules from `15` saved subassemblies, `$998,320` hardware) using **`6× Helios 2` + `2× Kronos 2` (recoverable `ALR-37` upper stage) + `6× Titan 2`** (**14/14 complete in `150 km` LKO** — all `17/17` modules docked).

---

## 1. Pre-Rollout Hardware & Subassembly Status

- **`Olympus` Subassemblies (`saves/OOPS/Subassemblies/Olympus M01–M05, M08–M17`):** `15` subassemblies split clean for `17` modules (`M04` and `M05` are symmetric Port/Stbd pairs flown twice as `M04/M06` and `M05/M07`). All `17` modules carry probe cores, reaction wheels, batteries, and `4×` `MP` `rcsblock-aero-5way-1` rings for self-docking after `100 m` standoff release.
  - **4 Propellant Arms on `M13`:** `M14` (`+Y`, `LFO`, `131.67 t`), `M15` (`-X`, pure `LH2`, `23.94 t`), `M16` (`+X`, `LCH4/Ox`, `106.22 t`), `M17` (`-Y`, `LH2/Ox`, `59.80 t`).
- **`SPH/Helios 2.craft` (`83` parts, `$290.8k`):** Already upgraded with `2× Clamp-O-Tron Sr.` internal bay ports (`CRG-120` fore + `CRG-240` aft, both `crossfeed = False`, `14.38 m` face-to-face, `6.47 m` W × `3.80 m` H, `40 t` cap). Fits `M04/M06`, `M05/M07`, and `M09/M10` (`6` flights).
- **`VAB/Titan 2` & `Subassemblies/Titan 2` (`85` parts, verified clean):** Staging split cleanly across S1+SRB -> SRB sep -> S2 -> `PRS-R2` chutes (`4×` Drogue `0.02 atm / 2,500 m` + `4×` Main `0.04 atm / 1,000 m`), `2× Z-4K` batteries (`0` blockers, `0` warnings; `4,755 m/s` Vac @ `85.9 t` Flight 1 stack, `3,774 m/s` Vac @ `150 t` max).

---

## 2. Proven Launch Fleet & Economics

| Launcher | Role & Flights | Payload Cap (`150 km` LKO) | Fairing / Bay Envelope | Gross / Net Cost per Flight | Recovery Mode |
|---|---|---:|---|---:|---|
| **`Helios 2`** | `6` flights (`M04–M07`, `M09–M10`) | `40 t` | `14.38 m L × 6.47 m W × 3.80 m H` (`CRG-120` + `CRG-240`) | `$290.8k` / **`$10.3k`** | `100%` runway SSTO (`FT-2B` verified) |
| **`Kronos 2`** | `2` flights (`M08` solo, `M11` solo) | `~50–57 t` | `AE-FF3` (`3.75 m` base, up to `12 m` max fairing dia) | `~$115k` / **`~$65k–$70k`** | Expendable S1; recoverable S2 (`ALR-37 'Intrepid'` + `PRS-R2` chutes) |
| **`Titan 2`** | `5` flights (dual-stacked heavy & depot modules) | `150 t` *(82–150 t zero-debris band)* | `AE-FF4` (`5.0 m` base, up to `18 m` max fairing dia) | `$219.8k` / **`$152.7k`** *(@ `95%` S2 rec; `$158.9k` @ `86%`)* | S1/SRBs suborbital; S2 parachutes to KSC (`4M+4D PRS-R2`, `5.1–5.4 m/s`) |
| **`Helios 1` / `Athena 3`** | `1–2` flights (Crew Commissioning) | `6` / `3` crew | Standard crew cabin | **`~$3k–$15k`** | Runway SSTO / KSC capsule |

---

## 3. Target Orbit & Power-First Assembly Order

- **Target Orbit:** `150.0 km × 150.0 km`, `0.0°` equatorial LKO (matches `Hestia 1` altitude for crew/fuel transfer, clears atmosphere cleanly, `115 km` rocket / `100 km` `Helios 2` phasing orbit below to stay `> 30 km` clear of MechJeb's `SMA/25` threshold).
- **Power-First Invariant:** Only **`M05`** (Port Solar Truss) and **`M07`** (Stbd Solar Truss) carry solar panels (`4× OKEB-45` each, **non-retractable** — keep stowed until docked and clear). Launching `M03+M02` -> `M04` -> `M05` first makes `Olympus` **permanently power-positive on Flight 3** before adding the lab, airlock, or active-cooling cryo arms (`M15`–`M17`).
- **Zero-Shuffle Docking Order:** Every stacked pair below docks directly to permanent ports already in orbit — zero temporary parking required. *(Alternative: swapping `M01` and `M17` to fly `M12+M17` at `149.4 t` and `M16+M01` at `141.1 t` raises total propellant from `97.2%` to `99.8%` wet if you are fine temporarily parking `M17` on `M12` Aft `G` until `M13` arrives.)*

```mermaid
flowchart TD
    F1["F1: M03 Core + M02 Hab (Titan 2, 85.9 t)"]
    F2["F2: M04 Port CMG Truss (Helios 2)"]
    F3["F3: M05 Port Solar Truss — POWER POSITIVE (Helios 2)"]
    F4["F4: M06 Stbd CMG Truss (Helios 2)"]
    F5["F5: M07 Stbd Solar Truss — FULL POWER (Helios 2)"]
    F6["F6: M08 Delphi Lab — DONE (Kronos 2, 21.7 t)"]
    F7["F7: M11 Airlock/Comms — DONE (Kronos 2, 15.8 t)"]
    F8["F8: M09 Port 30k Snack Pantry — DONE (Helios 2)"]
    F9["F9: M10 Stbd 30k Snack Pantry — DONE (Helios 2)"]
    F10["F10: M12 Depot Spine Fore + M01 Centrifuge — DONE (Titan 2, 125.8 t)"]
    F11["F11: M13 Depot 4-Arm Hub + M15 LH2 Arm — DONE (Titan 2, 137.6 t)"]
    F12["F12: M14 LFO Arm — DONE (Titan 2, 131.7 t)"]
    F13["F13: M16 Methalox Arm 100% — DONE (Titan 2, 106.2 t)"]
    F14["F14: M17 LH2/Ox Arm 100% — DONE (Titan 2, 59.8 t)"]
    F15["F15: Crew Commissioning + CRV-6 Lifeboats (3x4 Crew)"]

    F1 --> F2 --> F3
    F1 --> F4 --> F5
    F3 --> F6
    F3 --> F7
    F5 --> F8
    F5 --> F9
    F5 --> F10 --> F11 --> F12
    F11 --> F13
    F11 --> F14
    F6 --> F15
    F10 --> F15
```

---

## 4. Complete 12-Flight Launch Manifest & Docking Map

| Flt | Modules | Role | Launch Mass (Wet / Dry) | Launcher & Packing | Mating Interface (Module -> Station) | Ops & Clearance Notes | Net Cost |
|---:|---|---|---:|---|---|---|---:|
| **1** | **`M03 + M02`** *(DONE)* | Core `Harbour` Hub + Fwd Hab/ECLSS | **`85.87 t`** (`62.82 t` dry) | `Titan 2` (`AE-FF4`, `27.9 m` stack) | Station root (`150 km`, `0°` eq); pre-mated `M02` Aft `G` -> `M03` Fore `G` | Complete (`missions/olympus_f1/report.md`, `+$95.4k` S2 recovery) | `$152.7k` |
| **2** | **`M04`** *(DONE)* | Port Thermal / CMG Truss | **`13.28 t`** (`7.28 t` dry) | `Helios 2` Bay (`12.2 m` L) | `M04` `O25` -> `M03` Port `Sr.` | Complete (`+$280.2k` `Helios 2` runway recovery) | `$10.3k` |
| **3** | **`M05`** *(DONE)* | Port Solar Truss (`4× OKEB-45`) | **`11.05 t`** (`5.05 t` dry) | `Helios 2` Bay (`10.9 m` L) | `M05` `octo` -> `M04` Outbd `octo` | Complete — **station permanently power-positive** (`+$279.7k` recovery) | `$10.3k` |
| **4** | **`M06`** *(DONE)* | Stbd Thermal / CMG Truss (`M04` sub) | **`13.28 t`** (`7.28 t` dry) | `Helios 2` Bay (`12.2 m` L) | `M06` `O25` -> `M03` Stbd `Sr.` | Complete (`+$280.7k` recovery; verified `4.5°` approach & smooth handoff) | `$10.3k` |
| **5** | **`M07`** *(DONE)* | Stbd Solar Truss (`M05` sub) | **`11.05 t`** (`5.05 t` dry) | `Helios 2` Bay (`10.9 m` L) | `M07` `octo` -> `M06` Outbd `octo` | Complete — **`100%` Power & Thermal Spine assembled** | `$10.3k` |
| **6** | **`M08`** *(DONE)* | Zenith `Delphi` Lab + `Astrolabe` Dome | **`21.67 t`** (`19.48 t` dry) | `Kronos 2` (`AE-FF3`, `6.6 m` W) | `M08` Nadir `Sr.` -> `M03` Zenith `Sr.` | Complete (`M08` docked; `Kronos 2` S2 recovered `14.6 km` E of KSC) | `~$68k` |
| **7** | **`M11`** *(DONE)* | Nadir Airlock / Comms / Cupola | **`15.76 t`** (`10.79 t` dry) | `Kronos 2` (`AE-FF3`, `6.5 m` W) | `M11` Zenith `Sr.` -> `M03` Nadir `Sr.` | Complete (`M11` docked; `Kronos 2` S2 landed `1.39 km` NW of KSC, `+$53.6k` recovery) | `~$68k` |
| **8** | **`M09`** *(DONE)* | Port `30k` Snack Pantry | **`39.56 t`** (`9.16 t` dry) | `Helios 2` Aft Bay (`8.66 m` L) | `M09` `Sr.` -> `M03` Port-Lower `Sr.` | Complete (`M09` docked; `+$278.1k` `Helios 2` runway recovery) | `$10.3k` |
| **9** | **`M10`** *(DONE)* | Stbd `30k` Snack Pantry | **`39.56 t`** (`9.16 t` dry) | `Helios 2` Aft Bay (`8.66 m` L) | `M10` `Sr.` -> `M03` Stbd-Lower `Sr.` | Complete (`+$278.4k` recovery) — **Core Hab/Science Station `100%` operational** | `$10.3k` |
| **10** | **`M12 + M01`** *(DONE)* | Depot Spine Fore + Fore Berth/`Mercury` Centrifuge | **`125.82 t`** (`38.82 t` dry) | `Titan 2` (`AE-FF4`, `27.9 m` stack) | `M12` Fore `G` -> `M03` Aft `G`; `M01` Aft `G` -> `M02` Fore `G` | Complete (`M12+M01` docked; `Titan 2` S2 recovered `~4.6 km` E of KSC, `+$94.7k`) | `$152.7k` |
| **11** | **`M13 + M15`** *(DONE)* | Depot 4-Arm Hub + Pure `LH2` Arm (`-X`) | **`137.56 t`** (`33.09 t` dry) | `Titan 2` (`AE-FF4`, `26.3 m` stack) | `M13` Fore `G` -> `M12` Aft `G`; `M15` Root `G` -> `M13` `-X` `G` | Complete (`M13+M15` docked; `Titan 2` S2 recovered `+$92.7k`; enable `M15` ZBO) | `$152.7k` |
| **12** | **`M14`** *(DONE)* | Depot Arm `+Y` (`LFO`) | **`131.67 t`** (`17.07 t` dry) | `Titan 2` (`AE-FF4`, `13.7 m` solo) | `M14` Root `G` -> `M13` `+Y` `G` | Complete (`M14` docked; `Titan 2` S2 landed upright `9.0 km` W of KSC, `+$94.6k`) | `$152.7k` |
| **13** | **`M16`** *(DONE)* | Depot Arm `+X` (`LCH4/Ox`) | **`106.22 t`** (`12.24 t` dry) | `Titan 2` (`AE-FF4`, solo) | `M16` Root `G` -> `M13` `+X` `G` | Complete (`M16` docked; `Titan 2` S2 landed upright `2.65 km` WNW of KSC) | `$152.7k` |
| **14** | **`M17`** *(DONE)* | Depot Arm `-Y` (`LH2/Ox`) | **`59.80 t`** (`12.23 t` dry) | `Titan 2` (`AE-FF4`, solo) | `M17` Root `G` -> `M13` `-Y` `G` | Complete (`M17` docked; `Titan 2` S2 landed upright `2.37 km` WNW of KSC, `+$97.1k`) — **17/17 Docked** | `$152.7k` |

### Post-Assembly Commissioning (`Flight 13`)
- **`Helios 1` / `Athena 3` (`~$3k–$15k`):** Bring initial crew (`3` Engineers + `4` Scientists + `2` Pilots, transferring/retiring `Hestia 1` crew):
  1. Seat `3` Engineers -> deploy `Mercury` centrifuge (`+14` seats -> `113` total, `+14` SoilRecycler capacity).
  2. Seat `4` Scientists in **`SDV-6 'Delphi'`** (`4×` science/day) + `2` Pilots in **`SDV-G4 'Astrolabe'`** (multi-hop Probe Control Point).
  3. Manually activate all `12` SoilRecyclers + `Delphi` Lab (default `OFF` in `.craft`) and confirm CryoTanks ZBO cooling on `M15`–`M17`.
  4. Verify all external visiting docking ports remain `crossfeed = False`.
- **Propellant delivered by Flight 12 (zero tanker required):** `252 t` `LFO` (`100%`), `162k` pure `LH2` (`100%`), `107.9k / 7.2k` `LH2/Ox` (`100%`), `~33.4k / 11.1k` `LCH4/Ox` (`82.5%`), `100%` `MP`, and `100%` `Snacks` (`97.2%` of total station propellant).

---

## 5. Total Budget Rollup (`$3.98M` Cash on Hand)

| Category | Flights | Net Cost |
|---|---:|---:|
| **`Helios 2` Cargo Sorties** (`M04–M07`, `M09–M10`) | `6` | **`$61.8k`** (`$10.3k` × 6) |
| **`Kronos 1` Dual Sortie** (`M08 + M11`) | `1` | **`$103.5k`** |
| **`Titan 2` Heavy & Dual Sorties** (`95%` S2 chute recovery) | `5` | **`$763.5k`** (`$152.7k` × 5; `$794.5k` @ `86%` actual) |
| **Core Assembly Launch Total (`17` modules)** | **`12`** | **`$928.8k`** |
| Commissioning Crew Sortie (`Helios 1`) | `+1` | `~$3k` |
| Station Hardware (`SPH/Olympus Station.craft`) | — | **`$998.3k`** |
| **All-In Station + Launch Total** | **`13`** | **`~$1.93M`** *(leaves `~$2.05M` cash reserve)* |
