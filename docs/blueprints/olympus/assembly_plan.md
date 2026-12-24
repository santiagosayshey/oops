# `Olympus` Orbital Station — Master Modular Assembly Plan

Authoritative 16-flight orbital construction plan for **`Olympus Station`** (`SPH/Olympus Station.craft`, `270` parts, `740.11 t` wet / `236.97 t` dry, `$942,456` station hardware, `99` base seats / `113` deployed, `16` self-docking modules) using a **100% reusable launch architecture** (`6× Helios 2` + `10× 5.0 m Reusable Rocket SSTO`) targeting **`~$385k–$430k` net campaign launch cost** (under the `$500k` launch budget cap).

---

## 1. Pre-Split SPH Polish Checklist (`SPH/Olympus Station.craft`)

Verified clean (`0` Studio warnings, `0` docking size mismatches across `47` ports + `2` airlocks, `0` `LFO` RCS blocks, `64× MP` `rcsblock-aero-5way-1` in `4×` rings on all `16` modules, `"Olympus Space Station"` spelling fixed, all `17` external visiting berths + `2` airlocks `crossfeed = False`). Complete these 4 quick SPH tweaks before saving subassemblies/module craft:

1. **Delete remaining `4× navLight1` on `M01`:** Still surface-attached to `restock-drone-core-375-1` (drops station to `266` parts, `0` lights).
2. **Boost `M12` (Depot Spine Fore) `MP` reserve:** Currently carries only `80 MP` (`~7.5 m/s` RCS Δv on `83.9 t` — too tight for safe final docking). Swap its `4× radialRCSTank` for `~400–600 MP` (e.g. `4× FL-R25` or `Stratus-V Cylindrified`), tucked inside `<= 4.5 m` radius so `M12` clears `RHF-50` or `RHF-75` cleanly.
3. **Verify `M16` tip tank (`hydrogen-375-2_820759781`):** Currently set to `LH2/O` (`35,964 LH2 + 2,398 Ox`) rather than `Methalox` (if intentional mixed arm, leave as-is; switching to `Methalox` raises `M16` from `90.75 t` to `106.2 t` wet -> launch at `~82%` fuel on the `5 m` SSTO).
4. **Optional cosmetic & isolation polish:** Straighten the `~15°` roll / fore-aft asymmetry on `M12`'s `"Space Station"` banners; optionally set `crossfeed = False` on the `M03 <-> M12` depot neck (`Grande` pair) if you want depot `MP` (`19,080` units) isolated from core station RCS.

---

## 2. Reusable Launch Fleet & Prerequisites

| Launcher | Role & Flights | Payload Cap (`150 km` LKO) | Fairing / Bay Envelope | Est. Net Cost / Flight | Prerequisites Before Flight 1 |
|---|---|---:|---|---:|---|
| **`Helios 2`** | `6` flights (`M04–M07`, `M09–M10`) | `40 t` | `14.96 m L × 6.00 m W × ~3.80 m H` (`CRG-120` + `CRG-240`) | **`~$10.3k`** *(fuel only)* | Install & flight-verify internal `CRG-240` docking cradle in `SPH/Helios 2.craft` (`FT-3` check w/ `8 km` Shuttle reentry) |
| **`5.0 m` Reusable Rocket SSTO** *(New Vehicle)* | `10` flights (`M01–M03`, `M08`, `M11–M16`) | **`~85–90 t`** *(target)* | **`RHF-50`** (`4.79 m` ID, up to `19.75 m` CL) or **`RHF-75` Hammerhead** (`7.185 m` ID, up to `29.63 m` CL via `5 m -> 7.5 m` adapter) | **`~$32k–$38k`** *(fuel + ~3% KSC recovery margin)* | Build & prove via `FT-1`/`FT-2` using upgraded **`ALR-50`** (longer legs + booster mount), **`AF-50`**, **`RHF-50` / `RHF-75`**, Methalox/Hydrolox core (`~550 t` pad wet, `~3,850 m/s` Vac), and `fsw/` ZEM/ZEV KSC landing |
| **`Helios 1` / `Athena 3`** | `1–2` flights (Crew Commissioning) | `6` / `3` crew | Standard crew cabin | **`~$3k–$15k`** | Transfer `Hestia 1` crew + launch `3` Engineers, `4` Scientists, `2` Pilots |

> [!IMPORTANT]
> **Why `RHF-75` Hammerhead is needed on `5–7` of the `10` SSTO flights:** `M03` (`5.38 m` W), `M08` (`6.50 m` W), `M11` (`6.82 m` W), `M12` (`~4.8 m`), and `M13` (`5.9 m` W) exceed `RHF-50`'s `4.79 m` inner barrel diameter, while `M14–M16` (`4.57–4.59 m` w/ side ports) fit `RHF-50 ComicallyLong` tightly (`0.10 m` margin) or `RHF-75 MedLong` with generous clearance. Mounting `RHF-75` atop a `5 m -> 7.5 m` structural adapter gives clean aero shrouding on the exact same reusable `5.0 m` SSTO booster!

---

## 3. Target Orbit & Power-First Assembly Order

- **Target Orbit:** `150.0 km × 150.0 km`, `0.0°` equatorial LKO (matches `Hestia 1` altitude for easy crew/fuel transfers, clears Kerbin atmosphere cleanly, `~10.7 min` eclipse vs `~59 min` battery endurance at full load, easy `120 km` phasing orbit below for fast rendezvous).
- **Power-First Invariant:** Only **`M05`** (Port Solar Truss) and **`M07`** (Stbd Solar Truss) carry solar panels (`4× OKEB-45` each, **non-retractable** — keep stowed until docked and clear of adjacent modules!). Launching **`M03` -> `M04` -> `M05`** first brings the station **permanently power-positive on Flight 3** before adding any habs, labs, or active-cooling cryo tanks (`CryoTanks` ZBO draws `9.54 EC/s` once `M15`/`M16` arrive).

```mermaid
flowchart TD
    F1["F1: M03 Core / 6-Way Hub (5m SSTO, RHF-75 Long)"]
    F2["F2: M04 Port CMG Truss (Helios 2)"]
    F3["F3: M05 Port Solar Truss — POWER POSITIVE (Helios 2)"]
    F4["F4: M06 Stbd CMG Truss (Helios 2)"]
    F5["F5: M07 Stbd Solar Truss — FULL POWER (Helios 2)"]
    F6["F6: M02 Hab / ECLSS (5m SSTO, RHF-50 Long)"]
    F7["F7: M01 Fore Berth + Mercury Centrifuge (5m SSTO, RHF-50 CL)"]
    F8["F8: M08 Zenith Delphi Lab + Astrolabe (5m SSTO, RHF-75 ML)"]
    F9["F9: M11 Nadir Airlock + Comms (5m SSTO, RHF-75 Med)"]
    F10["F10: M09 Port 30k Snack Pantry (Helios 2)"]
    F11["F11: M10 Stbd 30k Snack Pantry (Helios 2)"]
    F12["F12: M12 Depot Spine Fore (5m SSTO, RHF-75 Med)"]
    F13["F13: M13 Depot Spine Aft + Hub @ 65% LFO (5m SSTO, RHF-75 Long)"]
    F14["F14: M15 Depot Arm B LH2/O @ 100% (5m SSTO, RHF-75 ML)"]
    F15["F15: M16 Depot Arm C CH4/LH2O @ 95-100% (5m SSTO, RHF-75 ML)"]
    F16["F16: M14 Depot Arm A LFO @ 60% (5m SSTO, RHF-75 ML)"]
    F17["F17: Crew Commissioning + Mercury Deploy (Helios 1)"]

    F1 --> F2 --> F3
    F1 --> F4 --> F5
    F3 --> F6 --> F7
    F5 --> F8
    F5 --> F9
    F5 --> F10
    F5 --> F11
    F5 --> F12 --> F13
    F13 --> F14
    F13 --> F15
    F13 --> F16
    F7 --> F17
    F8 --> F17
    F11 --> F17
```

---

## 4. Complete 16-Flight Launch Manifest & Docking Map

All `16` modules carry their own probe core, reaction wheels, battery bank, and a balanced `4×` ring of `MP` `rcsblock-aero-5way-1` thrusters, so **every module self-docks after `100 m` standoff release** (zero separate orbital tug required!). Launchers release payloads in stable `150 km` orbit, back away cleanly, and return autonomously to KSC.

| Flight | Mod | Role | Launch Mass (Dry / Full) | Launcher & Fairing / Bay | Mating Interface (Module -> Station) | Milestone & Ops Notes | Est. Net Cost |
|---:|---|---|---:|---|---|---|---:|
| **1** | **`M03`** | Core / `Harbour` 6-Way Hub | **`43.78 t`** (`31.53 / 43.78`) | `5m SSTO` + `RHF-75 Long` | Station root (`150 km`, `0°` eq) | `16,200 EC` bank (~2.4 h idle); park SAS Prograde/Normal & launch F2–F3 promptly | `~$35k` |
| **2** | **`M04`** | Port Thermal / CMG Truss | **`13.28 t`** (`7.28 / 13.28`) | `Helios 2` Bay (`12.2 m`) | `M04` `O25` -> `M03` Port `Sr.` | Adds `+34,750 EC` bank + `55 kNm` CMGs + `1,500 kW` radiators | `~$10.3k` |
| **3** | **`M05`** | Port Solar Truss (`4× OKEB-45`) | **`11.05 t`** (`5.05 / 11.05`) | `Helios 2` Bay (`10.9 m`) | `M05` `octo` -> `M04` Outbd `octo` | **Deploy Port Solar -> Station permanently power-positive!** *(non-retractable)* | `~$10.3k` |
| **4** | **`M06`** | Stbd Thermal / CMG Truss | **`13.28 t`** (`7.28 / 13.28`) | `Helios 2` Bay (`12.2 m`) | `M06` `O25` -> `M03` Stbd `Sr.` | Symmetric CMGs + thermal radiators | `~$10.3k` |
| **5** | **`M07`** | Stbd Solar Truss (`4× OKEB-45`) | **`11.05 t`** (`5.05 / 11.05`) | `Helios 2` Bay (`10.9 m`) | `M07` `octo` -> `M06` Outbd `octo` | **Deploy Stbd Solar -> `100%` Power & Thermal Spine complete** (`107k EC` bank) | `~$10.3k` |
| **6** | **`M02`** | Forward Hab / ECLSS | **`42.09 t`** (`31.29 / 42.09`) | `5m SSTO` + `RHF-50 Long` | `M02` Aft `G` -> `M03` Fore `G` | `100%` wet (`4.04 m` dia × `10.9 m` L fits `RHF-50 Long` cleanly) | `~$35k` |
| **7** | **`M01`** | Fore Berth + `Mercury` Centrifuge | **`34.89 t`** (`26.49 / 34.89`) | `5m SSTO` + `RHF-50 CL` | `M01` Aft `G` -> `M02` Fore `G` | `16.5 m` L -> needs `RHF-50 ComicallyLong`; keep centrifuge stowed until 3 Eng arrive | `~$35k` |
| **8** | **`M08`** | Zenith `Delphi` Lab + `Astrolabe` | **`21.67 t`** (`19.48 / 21.67`) | `5m SSTO` + `RHF-75 MedLong` | `M08` Nadir `Sr.` -> `M03` Zenith `Sr.` | `6.5 m` wide -> `RHF-75`; adds `4×` Lab + multi-hop Probe Control dome | `~$35k` |
| **9** | **`M11`** | Nadir Airlock / Comms / Cupola | **`15.76 t`** (`10.80 / 15.76`) | `5m SSTO` + `RHF-75 Med` | `M11` Zenith `Sr.` -> `M03` Nadir `Sr.` | `6.82 m` wide (`2×` airlocks) -> `RHF-75`; brings `4× 88-88` (`20 Mit/s`) + `RA-100` | `~$35k` |
| **10** | **`M09`** | Port `30k` Snack Pantry | **`39.56 t`** (`9.16 / 39.56`) | `Helios 2` Bay (`8.6 m`) | `M09` `Sr.` -> `M03` Port-Lower `Sr.` | Near `40 t` `Helios 2` limit (`0.44 t` margin; optional offload `1–2 t` Snacks) | `~$10.3k` |
| **11** | **`M10`** | Stbd `30k` Snack Pantry | **`39.56 t`** (`9.16 / 39.56`) | `Helios 2` Bay (`8.6 m`) | `M10` `Sr.` -> `M03` Stbd-Lower `Sr.` | Brings station to `79.2k` Snacks — **Core Hab/Science Station 100% operational** | `~$10.3k` |
| **12** | **`M12`** | Depot Spine Fore (`Olympus` Sign) | **`83.85 t`** (`11.53 / 83.85`) | `5m SSTO` + `RHF-75 Med` | `M12` Fore `G` -> `M03` Aft `G` | `100%` wet (`72 t` LFO); **fix `80 MP` -> `400+ MP` before launch!** | `~$36k` |
| **13** | **`M13`** | Depot Spine Aft + 3-Arm Hub | **`~87.0 t`** (`25.57 / 111.97`) | `5m SSTO` + `RHF-75 Long` | `M13` Fore `G` -> `M12` Aft `G` | Launch at **`~65%` LFO** (`~47 t` LFO + `100%` `12 t` MP + `2.4 t` Snacks) | `~$36k` |
| **14** | **`M15`** | Depot Arm B `240°` (`LH2`+`LH2/O`) | **`35.90 t`** (`7.11 / 35.90`) | `5m SSTO` + `RHF-75 MedLong` | `M15` Root `G` -> `M13` `240°` `G` | `100%` wet; enable CryoTanks ZBO immediately on dock (powered by `M05`/`M07`) | `~$35k` |
| **15** | **`M16`** | Depot Arm C `120°` (`CH4`+`LH2/O`) | **`~88–90.8 t`** (`13.12 / 90.75`) | `5m SSTO` + `RHF-75 MedLong` | `M16` Root `G` -> `M13` `120°` `G` | `97–100%` wet (or `~82%` if tip tank switched to Methalox); balances `M15` | `~$36k` |
| **16** | **`M14`** | Depot Arm A `0°/+Y` (`LFO`) | **`~88.0 t`** (`17.07 / 131.67`) | `5m SSTO` + `RHF-75 MedLong` | `M14` Root `G` -> `M13` `0°` `G` | Launch at **`~60%` LFO** (`~64.3 t` LFO + `100%` `6.6 t` MP) — **16/16 Modules Docked!** | `~$36k` |

### Post-Assembly Commissioning & Optional Top-Off
- **Flight 17 (`Helios 1` / `Athena 3`, `~$3k–$15k`):** Bring initial `Olympus` crew (`3` Engineers + `4` Scientists + `2` Pilots, plus transfer/retire `Hestia 1` crew):
  1. Seat `3` Engineers -> **deploy `Mercury` centrifuge** (`+14` seats -> `113` total, `+14` SoilRecycler capacity).
  2. Seat `4` Scientists in **`SDV-6 'Delphi'`** (`4×` science/day) + `2` Pilots in **`SDV-G4 'Astrolabe'`** (multi-hop Probe Control Point + hologram dome).
  3. **Manually activate all `12` SoilRecyclers + `Delphi` Lab** (all default `OFF` in `.craft`!).
  4. Verify all `17` external visiting docking ports remain `crossfeed = False` and CryoTanks ZBO cooling is active on `M15`/`M16`.
- **Optional Flight 18 (`5m SSTO` LFO Tanker, `~$35k`):** Only needed if you want the remaining `~68.7 t` of `LFO` topped off (`M13` `+25 t`, `M14` `+43.7 t`). Even without Flight 18, `Olympus` finishes Flight 16 with **`~183 t` LFO (`~73%`), `100%` `LH2`, `100%` `Methalox`, `100%` `MP`, and `100%` `Snacks`** already in orbit!

---

## 5. Total Budget Rollup (vs `$500k` Cap)

| Category | Flights | Net Launch Cost |
|---|---:|---:|
| **`Helios 2` Cargo Sorties** (`M04–M07`, `M09–M10`) | `6` | **`~$62k`** (`$10.3k` × 6) |
| **`5.0 m` Reusable Rocket SSTO Sorties** (`M01–M03`, `M08`, `M11–M16`) | `10` | **`~$354k`** (`~$35.4k` avg × 10) |
| **Core Assembly Total (`16` flights)** | **`16`** | **`~$416k`** *(**`$84k` under `$500k` cap!**)* |
| Optional Commissioning (`Helios 1`) + LFO Top-Off (`5m SSTO`) | `+2` | `+$38k` (`~$454k` grand total — still under `$500k`) |
| Station Hardware (`SPH/Olympus Station.craft`) | — | `$942,456` |

*(Compare vs existing expendables: `6× Helios 2` + `5× Kronos 1` + `1× Atlas 2` + `4× Titan 2` = `~$1.18M` launch cost — the reusable `5.0 m` SSTO pays for itself more than twice over on `Olympus` alone!)*
