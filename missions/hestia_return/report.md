# Hestia Return — Post-Flight Debrief

## 1. Outcome & Cost
- **Result:** Full mission success (`0` crew at launch, `4` crew safely returned from `Hestia 1`: Leested, Munbro, Jouki, Lagergee; `0` aborts, `0` unplanned handovers, `1` planned manual docking/embarkation handover). `Helios 2` flew an uncrewed SSTO ascent to `106.1 × 106.1 km`, auto-rendezvoused to `137.3 m` standoff off `Hestia 1`, embarked all `4` crew (retiring `Hestia 1` to uncrewed status and yielding `15` non-Original crew available for `Olympus CRV-6` lifeboats), and completed a fully automated daylight reentry and KSC Runway 09 landing (`82/82` parts intact). Flight logs: `1` script (`85` LOC), `834` samples, `36` events, `5` lossless WebPs (`4` scripted + `1` manual).
- **Window:** `Y38 D134 05:41:18` (`UT 343,352,478.3`) -> `Y38 D135 05:05:22` (`UT 343,371,922.9`), **`5h 24m 05s` MET** (`31m 19s` wall `20:56:43–21:28:03`, including `6m 09s` manual docking/crew transfer).
- **Craft:** `SPH/Helios 2` (`214.5 t` runway live / `214.80 t` offline, `82` parts, `4× nfa-multimodal-25-2` `CUTLASS`, `2× oops-prs-radial-2` drag chutes, `12,891 LF` / `1,660 MP` at launch).
- **Economy:** Launch `-$289,853`, KSC Runway 09 recovery `+$280,754` (`96.9%` recovery) -> **`-$9,099` net cost** (propellant only).
- **Reentry & Runway 09 Touchdown:** Entry (`69.8 km`, `2,135 m/s`, `M7.39`, `Pe 34.3 km`): peak skin `1,424 K` FSW (`1,274 K` JSONL at `43.7 km`), reentry aero peaks `1.67 g` / `10.22 kPa` (`2.25 g` / `11.66 kPa` during post-handoff jet descent). Switched `AirBreathing` at `9.11 km` (`lon -80.48°`, `253 m/s`, `M0.84`), cleared the western mountains automatically, aligned `ksc_09` gate (`1,160 m`, `110 m/s`, `0.2°` hdg err), gear down `5.93 km` (`327 m AGL`, `71 m/s`), touched down Runway 09 `(-0.0493°, -74.6329°)` at `62.4 m/s` (`-1.6 m/s` pre-contact sink, `2` drag chutes + progressive rear brakes `49% -> 130%`), full stop `(-0.0498°, -74.5974°)` in **`372 m`** (`10.3 s`, `2.06 g` braking peak, `132.0 t`).

## 2. Planned vs Actual Δv
| Stage / Leg | Planned / Budget | Actual Δv / Fuel | Residual | Notes |
|---|---:|---:|---:|---|
| Helios 2 SSTO Ascent (`100 km`) | `100 km` SSTO (`12,891 LF`) | `~891` CC + `248.4` circ (`8,173 LF`) | `1,203 m/s` Vac | Max-Q `222.4 kPa` (`7.86 km`), `2.90 g`, `1,792 K` skin; CC @ `21.5 km` (`1,534 m/s`); `106.1 × 106.1 km, 0.1°` |
| `Hestia 1` Rendezvous (`148.5 km`) | `~75 m/s` (`<= 25` orbits) | `~69 m/s` + `176 MP` (`281 LF / 345 Ox`) | `1,134 m/s` Vac | `1.95` phasing orbits; early standoff `137.3 m`, `RelV 0.33 m/s` (`151.4 × 146.2 km, 0.1°`, `138.1 t`) |
| Crew Embarkation (Manual) | `0 m/s` main (RCS only) | `0 m/s` + `274 MP` | `1,141 m/s` Vac* | `4` crew boarded (`138.1 -> 137.3 t`, `4,437 LF / 4,325 Ox / 1,192 MP`) |
| KSC Daylight Deorbit (`Pe 34 km`) | `~95 m/s` (`daylight=True`) | `93.9 m/s` (`93.6 + 0.3` trim) | `1,049 m/s` Vac | `Pe 34.3 km`, aim `(+0.05°, -79.27°)` (`2.6 km` err), `54.3°` sun (`338 LF / 413 Ox / 56 MP`) |
| Reentry & Runway 09 Approach | `AirBreathing` jet cruise | `265 LF / 3 Ox / 30 MP` | `3,834 LF / 3,909 Ox` | `1,106 MP` left; `132.0 t` at full stop (`82/82` parts) |

*\*Net `-0.8 t` change (`-274 MP` vs `+4` crew) increased remaining ClosedCycle vacuum Δv by `+7 m/s`.*

## 3. Anomalies & Workarounds
- **Zero flight anomalies** (`0` aborts, `0` warnings/errors, `0` manual flight interventions).
- **Cosmetic `AirBreathing` Δv telemetry (`1–2 m/s`):** During `AirBreathing` climb (`t=0–150 s`, `89` samples) and post-reentry jet return (`t>=18,809 s`, `348` samples), MechJeb `stage_stats` reported `1.0–1.1 m/s` and `1.7 m/s` (`2 m/s` in `craft.log_status` / `1 m/s` in `status.py`) because its simulator treats stored `IntakeAir` as a finite propellant buffer (`1.7 / 1.0 ≈ 214.5 / 132.0 t`). Immediately upon `ClosedCycle` switch (`21.5 km`, `t=151.6 s`), `stage_stats` tracked vacuum Δv accurately (`2,341.6 -> 1,049.4 m/s`). No operational impact (`verify_contract` uses `dV=SSTO`; orbital burns run in `ClosedCycle`).

## 4. Calibrated Constants & Follow-ups
- **Single-RPC MechJeb `stage_stats` telemetry verified (commit `b9b9448`):** Zero `38–46 s` kRPC stalls across the entire `31m 19s` run. Ascent JSONL sampling (`t=11–210 s`, `134` samples) held a smooth `1.44 s` median (`1.48 s` mean, `1.02–2.26 s` max), and the SSTO `DEBUG` loop (`92` lines) held `2.90 s` median (`2.85 s` mean, `5.41 s` max). Every wall gap `> 5.5 s` was an expected warp, maneuver-coast poll, manual docking handover (`369.4 s`), or exit WebP archive (`7.65 s`).
- **`Helios 2` KSC reentry & ridge profile confirmed:** Targeting `Pe 34.3 km` / ridge aim `8.0 km @ lon -79.5°` with `25°/25°/15°/15°` AoA handed off cleanly at `9.11 km / lon -80.48°` and cleared the western mountain ridge autonomously (resolving the `Helios 2 M1` manual ridge climb).
- **Next up:** `15` non-Original crew are now available on Kerbin for the `3×` 4-crew `Olympus CRV-6` lifeboat launches on `Kronos 2`.

## 5. FSW, Mission & Pipeline Refinements
- None.
