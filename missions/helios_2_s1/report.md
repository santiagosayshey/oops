# Helios 2 S1 — Post-Flight Debrief

## 1. Outcome & Cost
- **Result:** Partial science recovery (`+145.5` direct sci: `1,320.0 -> 1,465.5`, leaving `34.5` sci short of `1,500.0` `Orbital Megastructures`, to be closed by `Olympus` lab); full hull and crew recovery (`Munbro` + `Jouki`, `87/87` parts intact on KSC Runway 09). `1` runway pre-takeoff operator abort, `1` mid-flight operator detach/resume (`--from second_pass_science`), `2` planned handovers.
- **Window:** `Y39 D325 05:39:59` (`UT 356,679,599.4`) -> `Y39 D330 05:43:54` (`UT 356,787,834.2`), **`5d 0h 03m 55s` MET** (`62m 23s` wall `05:29:57–06:32:20`, incl. `23m 48s` EVA/script fix & `6m 36s` station upload). Telemetry: `3` runs (`961` samples, `60` events), `7` lossless WebPs.
- **Craft:** `SPH/Helios 2 S1` (`215.2 t` live / `215.32 t` offline, `87` parts, `4× nfa-multimodal-25-2` `CUTLASS`, `2× oops-prs-radial-2` drag chutes, `12,891 LF` / `1,660 MP` at launch).
- **Economy & Lab:** KSC Runway 09 recovery `+$316,403` -> **`~$11,187` net fuel cost**. `Olympus Station` lab updated to **`484.2` data (`~2,421` sci potential)** + `2.2` stored sci.

## 2. Planned vs Actual Δv
| Stage / Leg | Planned / Budget | Actual Δv / Fuel | Residual | Notes |
|---|---:|---:|---:|---|
| SSTO Ascent (`105 km`) | `105 km` SSTO (`12,891 LF`) | `~1,128` CC + `226.7` circ (`9,594 LF`) | `1,037 m/s` Vac | Max-Q `91.2 kPa` (`9.68 km`), `2.42 g`, `1,556 K` FSW (`1,363 K` JSONL); CC @ `21.3 km` (`1,441 m/s`); `110.2 × 110.1 km, 0.1°` |
| High-Space Ap Raise (`280 km`) | `~116 m/s` | `116.0 m/s` (`397 LF / 485 Ox / 41 MP`) | `922 m/s` Vac | `279.9 × 110.1 km, 0.1°` (`126.5 t`); low/high/2nd-pass science (`0 m/s` main) |
| Olympus Rendezvous (`148.5 km`) | `~175 m/s` (`<= 18` orbits) | `176 m/s` (`591 LF / 722 Ox / 158 MP`) | `746 m/s` Vac | Circ `109.9 × 109.5 km`, `7.18` phasing orbits; early standoff `211.3 m`, `RelV 0.16 m/s` (`152.6 × 145.9 km`) |
| Olympus Lab Upload (Manual) | `0 m/s` main (RCS only) | `0 m/s` + `309 MP` | `755 m/s` Vac* | Nose-port dock/upload/undock (`119.3 -> 118.1 t`, `2,305 LF / 2,598 Ox / 1,126 MP`) |
| KSC Daylight Deorbit (`Pe 34 km`) | `~95 m/s` (`daylight=True`) | `93.5 m/s` (`93.3 + 0.2` trim) | `663 m/s` Vac | `Pe 34.3 km`, aim `(+0.07°, -79.26°)` (`2.9 km` err), `15.5°` sun (`290 LF / 354 Ox / 51 MP`) |
| Reentry & Runway 09 Approach | `AirBreathing` jet return | `208 LF / 4 Ox / 24 MP` | `1,807 LF / 2,240 Ox` | `1,051 MP` left; `113.6 t` at full stop (`87/87` parts) |

*\*Burning `309 MP` (`-1.2 t`) during manual docking raised remaining ClosedCycle vacuum Δv by `+9 m/s`.*

## 3. Anomalies & Workarounds
- **Runway bay-closed abort (`05:30:05`, `UT 356,679,539`):** Initial script ran `do_science(ALL, COLLECT)` with `mk4cargo-2` closed after pre-flight shielding audit moved sensors inside the bay; `Atmosphere Analysis` returned empty (`stowed/shielded?`). Operator detached (`05:30:07`), added bay-open/4 s settle/close around runway science, and relaunched (`05:31:05`).
- **Dropped 2nd science pass (`05:40:59–06:04:48`, `UT 356,761,831–356,762,961`):** Pre-flight audit wrongly claimed KSP `Process in Lab` does not consume experiments, removing the 2nd pass. Operator paused at high-space handover, moved `25` Set #1 experiments via EVA to the cockpit, detached (`06:04:47`), patched `second_pass_science`, and resumed (`06:05:05`).
- **`Experiment Storage Unit` drained cockpit (`06:05:28–06:05:48`, `UT 356,764,200–356,765,094`):** `fsw/science.py`'s `collect_all_science()` fired `CollectAllAction` on every container (`mk4cockpit-1`, then `ScienceBox`). Contrary to Mission Author's claim, `ScienceBox` pulled `18` of `25` Set #1 experiments out of the cockpit (`25 -> 7`), causing subsequent low-space sweeps (`06:05:48–06:06:24`) to discard Set #2 as duplicates (`ScienceBox` stayed at `26`) and sending those `18` unique experiments into Olympus's lab instead of KSC recovery (`~200+` direct sci lost on recovery).
- **Magnetometer boom not auto-deployed/retracted (`05:38:12`, `05:40:57`, `06:05:27`):** `Magnetometer Report` skipped in low and high space while stowed; `stow_payload()` lacks `ModuleDeployablePart` retraction, requiring manual retraction during the Olympus handover.

## 4. Calibrated Constants & Follow-ups
- **`Helios 2 S1` thermal & KSC landing envelope:** Ascent peak `1,556 K` FSW (`1,363 K` JSONL @ `21.65 km`), `91.2 kPa` Max-Q, `2.42 g`. Reentry (`70.0 km`, `2,135 m/s`, `M7.40`, `Pe 34.3 km`): peak skin `1,385 K` FSW (`1,240 K` JSONL @ `44.41 km`), `1.59 g` / `14.06 kPa` aero (`2.64 g` / `14.48 kPa` post-handoff jet descent). Switched `AirBreathing` at `8.59 km` (`lon -80.30°`, `277 m/s`, `M0.92`), aligned `ksc_09` gate (`1,160 m`, `110 m/s`, `0.0°` err), gear down `5.98 km` (`326 m AGL`, `71 m/s`), Runway 09 touchdown `(-0.0491°, -74.6346°)` at `62.2 m/s` (`-1.7 m/s` sink, `2` drag chutes + `50% -> 126%` rear brakes), full stop `(-0.0494°, -74.6025°)` in **`336 m`** (`10.0 s`, `2.01 g` braking peak).
- **Follow-up:** `Olympus Station` lab (`484.2` data / `~2,421` sci potential, `2.2` stored) will close the remaining `34.5` sci for `Orbital Megastructures` (`1,500` sci).

## 5. FSW, Mission & Pipeline Refinements
- **Ground-up `fsw/science.py` redesign (operator-directed):** Decouple `collect_science` from `reenter_and_land()`, and replace blind bulk `CollectAllAction` / `do_science(ALL)` with craft- and container-aware science operations (explicit target container without cross-draining crewed pods, per-experiment targeting, and bay/boom state checks).
- **`fsw/payload.py`:** Add `ModuleDeployablePart` deploy/retract support to `deploy_payload()` and `stow_payload()` so booms like the Magnetometer deploy and retract cleanly.
- **`tools/status.py`:** Add `--containers` inspection to report per-container stored experiment counts and subjects live/offline.
- **Audit verification gate:** Verify KSP game-mechanic claims (lab experiment consumption, `CollectAllAction` cross-container pull) against live/ground truth before dropping mission steps or relying on container isolation.
