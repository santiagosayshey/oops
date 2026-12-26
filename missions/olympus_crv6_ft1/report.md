# Olympus CRV-6 FT-1 — Post-Flight Debrief

## 1. Outcome & Cost
- **Result:** Partial test / abort-recovery success (`0` crew). Ascent failed `1.16 s` after S1->S2 staging (`34.5 km`, `1,705 m/s`) when `oops-alr-375` exploded (`Kronos 2` S1+S2 lost). Manual Abort at `46.1 km` proved LES separation (`22`-part capsule intact, `Ap 95.8 km`), suborbital reentry, and staggered drogue-cut/main splashdown (`13.0 t` capsule recovered, `1,080 MP` untouched, `100%` EC). Orbital `Hummingbird` engine test (`engine_test_burn`), KSC-targeted `capsule_deorbit`, and `Kronos 2` S2 recovery remain untested. Scripts: `olympus_crv6_ft1.py` (`94` LOC) + `olympus_crv6_ft1_kronos.py` (`39` LOC, unused); `327` samples (`53 + 2 + 272`), `20` events, `1` WebP photo op.
- **Window:** `Y38 D133 04:57:32` (`UT 343,328,252.6`) -> `Y38 D133 05:11:50` (`UT 343,329,110.2`), **`14m 18s` MET** (`9m 35s` wall `18:41:44–18:51:18`, 3 runs: ascent + LES-still-attached abort + reentry).
- **Craft:** `VAB/Olympus CRV-6 FT-1` (`245.4 t` pad live / `246.48 t` offline, `64` parts, `5,492 m/s` pad live / `5,525 m/s` offline): `Kronos 2` (`S1` `nflv-engine-ar1c-1` + `S2` `3× cryoengine-harrier-1` retrofit) + `14.86 t` `Olympus CRV-6` (`command-mk4-1`, `HeatShield3`, `4× Hummingbird`, `2D+3M` `PRS`, `LaunchEscapeSystem`).
- **Economy:** Rollout `-$153,331`, LES/debris recovery `+$800`, capsule recovery `+$14,133` -> **`-$138,398` net cost**.
- **Suborbital Reentry & Splashdown:** `(+0.072°, -20.646°)` **Water**, **`6.2 m/s`** touchdown (`2.15 g` impact, `100%` EC). Entry (`95.8 × -360.3 km`): peak `1,665 m/s` (`38.5 km`), Mach `5.39` (`58.8 km`), `1,052 K` skin (`26.3 km`, blackout `27.8 km`), **`5.21 g`** aero / **`26.79 kPa`** Max-Q (`18.7 km`, `M3.42`), **`19.37 g`** (`17.16 g` FSW log) premature drogue spike (`17.1 km`), **`4.11 g`** main snatch (`1.90 km`), **`1.24 g`** main full inflate (`0.92 km`).

## 2. Planned vs Actual Δv
| Stage / Leg | Planned / Budget | Actual Δv | Residual | Notes |
|---|---:|---:|---:|---|
| Kronos 2 S1 Ascent | `2,453 SL / 2,711 Vac` | `~2,450 m/s` | `0 m/s` | Nominal MECO at `34.5 km`, `1,705 m/s`, `4.40 g` peak, `20.5 kPa` Max-Q (`5.8 km`), `1,157 K` skin |
| Kronos 2 S2 (`3× Harrier`) | `~950` orbit + `1,090` rec | `~0 m/s` | Lost | `oops-alr-375` exploded `1.16 s` post-staging (`34.5 km`) from collider clipping |
| CRV-6 LES (Contingency) | `0 m/s` (drop `60 km`) | Manual Abort | Spent | Fired cleanly at `46.1 km` (`1,648 m/s`, `Ap 94.9 -> 95.8 km`); `Decoupler.3` clean |
| CRV-6 `4× Hummingbird` | `~160 m/s` (`775` / `904`* Vac) | `0 m/s` | `904 m/s`* | Untested (`1,080/1,080 MP` full, `869 m/s` SL at splashdown, `13.0 t` solo mass) |

*\*`775 m/s` Vac offline includes LES mass; `904 m/s` Vac (`869 m/s` SL) live solo post-LES.*

## 3. Anomalies & Workarounds
- **`Kronos 2` S2 `oops-alr-375` explosion (`18:43:53`, `34.5 km`, `1,705 m/s`, `1,157 K`):** `1.16 s` after S1->S2 staging, `oops-alr-375` exploded (`KSP.log`) because the first `3× Harrier` retrofit offset `EnginePlate3` (`+0.47 m`) and `3× cryoengine-harrier-1` (`+0.86 m`) `0.23 m` inside `oops-alr-375`'s bottom collider. Manual Abort at `46.1 km` detached the intact `22`-part capsule (`Ap 95.8 km`).
- **Premature supersonic drogue deployment (`18:47:34`, `18,244 m` radar, `973 m/s`, `M3.26`):** `phases.reenter()` pre-armed drogues at `88.5 km`; `oops-prs-radial-1` (`MinP 0.025 atm`) popped at `18.24 km` right at Peak-Q (`26.7 kPa`), braking `970 -> 285 m/s` in `6.2 s` and spiking **`19.37 g`** in JSONL (`17.16 g` FSW loop). Uncrewed hull survived, but load is unsafe for crew.
- **LES-attached `is_solo` abort (`18:44:27`, `58.8–60.8 km`):** First `--from capsule_reentry` aborted (`"forbidden stage still attached"`) while spent `LaunchEscapeSystem` remained on nose `dockingPort2` (`Stg 4`, `Eng 0/1`). Operator jettisoned LES (`Stg 4 -> 3`) and resumed cleanly at `86.0 km`.
- **Chute warp pinned at `1x` under drogues (`18:47:34–18:49:52`, `136.6 s` real time):** `select_chute_physics_warp()` returned `1x` across the entire `18.2 -> 2.0 km` drogue leg because `mains_pending=True`, then dropped early to `1x` at `113 m` (`18 s` before splashdown; brief manual `3x` tap at `54 m` snapped back to `1x`).

## 4. Calibrated Constants & Follow-ups
- **CRV-6 staggered chute baseline (`13.0 t`, `2× radial-1` drogue + `1× inline-125` + `2× radial-1` main):** Drogue full deploy `2,471 m` radar (`72.2 m/s`, `1.70 g` -> `46 m/s`); main arm & `2/2` drogue cut `1,999 m` (`46 m/s`, `69 ms` cut lag); main semi-deploy `1,967 m` (`50 m/s`, `4.11 g` snatch -> `17.5 m/s` steady); main full deploy `1,001 m` (`17.4 m/s`, `1.24 g` -> **`6.2–6.3 m/s`** steady, `6.2 m/s` splashdown). Staggered cut-on-main-deploy worked cleanly.
- **CRV-6 LES abort capability:** Proven at `46.1 km` / `M5.1` (`Decoupler.3` + `LaunchEscapeSystem` cleared failing S2 with intact `22`-part capsule and `100%` EC).
- **Follow-ups:** Fix `Kronos 2` S2 `EnginePlate3` + `3× Harrier` offset below `oops-alr-375` collider, fix vacuum drogue pre-arm and chute warp below, then fly uncrewed `CRV-6 FT-1B` before any crewed `Olympus` launch.

## 5. FSW, Mission & Pipeline Refinements
- **Stop vacuum drogue pre-arm on staggered craft (`fsw/phases.py`):** When `stagger_prearm=True`, post-blackout control (crew or fixed omni `SurfAntenna`) is already guaranteed — skip pre-arming drogues at `88.5 km` so `reenter_and_land()` arms them at its `<= 5.0 km, < 450 m/s` gate (avoiding `19.4 g` supersonic opens).
- **Phased chute physics warp (`fsw/reentry_guidance.py`, `fsw/reentry.py`):** Replace `mains_pending -> 1x` with operator-requested profile: `3x` before drogue full deploy -> `1x` inflate -> `4x` before main arm/cut -> `1x` pop-out -> `4x` before main full deploy -> `1x` inflate -> `4x` until `5 s` ETA before touchdown.
- **Explicit `is_solo()` diagnostics (`fsw/phases.py`):** Report the specific docked port or offending part name on `is_solo()` failure instead of generic `"forbidden stage still attached"` (e.g., spent LES still on `dockingPort2`).
- **Pre-flight collider clearance check (`tools/inspect_craft.py`):** Flag `EnginePlate*` / cluster engines offset vertically inside an adjacent tank/ALR collider on `Kronos 2`-class retrofits.
