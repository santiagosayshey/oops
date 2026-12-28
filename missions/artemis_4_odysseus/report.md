# Artemis 4 Odysseus — Post-Flight Debrief

## 1. Outcome & Cost
- **Result:** Nominal delivery & booster recovery (`0` crew, `0` hull losses, `1` operator detach at dark-side standoff, `1` `--from booster_deorbit` resume); `103` LOC script, `406` + `426` telemetry samples (`14` + `19` events).
- **Window:** `UT 360,909,669` -> `360,931,900` (`6 h 10 m` / `1.03` Kerbin days MET: `105.9 min` Run 1, `29.4 min` manual sunrise wait + berthing, `235.3 min` Run 2 incl. `199.1 min` daylight deorbit coast).
- **Craft:** `VAB/Odysseus 1` (`750.0 t` pad, `14,671 m/s` Vac: `Titan 2 S1` + `Titan 2 S2` + `Odysseus 1` `~98.0 t` wet).
- **Economy:** Launch rollout `-$1,145,756`, `Titan 2 S2` land recovery `+$97,040` -> **`$1,048,716` net**.
- **End State:** `Odysseus 1` berthed cleanly at `Olympus Station` (`152.2 × 146.0 km`, `0.07°` inc; `2` labs, `699,820 / 701,892 u` LH2). `Titan 2 S2` landed upright at `(-0.0009°, -75.2044°)` (**`6.85 km` WNW** of KSC, `7.4 m/s`, `47.3 t`, `1,067 m/s` residual).

## 2. Planned vs Actual Δv
| Stage / Leg | Planned / Budget | Actual Δv | Residual | Notes |
|---|---:|---:|---:|---|
| Titan 2 S1 (SRBs + Core) | `< 3,250 m/s` Vac cap | `~2,650 m/s` | `0 m/s` | SRB sep `18.7 km`; suborbital S1 sep `45.0 km` (`50.9 × -411.6 km`); Max-Q `20.6 kPa` |
| Titan 2 S2 Ascent + Circ (`115 km`) | `~700–800 m/s` | `~706 m/s` | `837 m/s` (stacked) | Fairing `55.0 km`; MECO `56.9 km`; circ `52.5 m/s` (`115.2 × 115.2 km`, `167.7 t`) |
| Olympus Rendezvous (`115 -> 150 km`) | `~60–80 m/s` direct | `490 m/s` | `348 m/s` (`1,150` solo) | MechJeb flew `437.5 km` Ap phasing ellipse (`194` transfer + `286` brake + `11` close) |
| Titan 2 S2 Burnoff (solo) | `~750 m/s` (`-> 400`) | `2.6 m/s` | `1,147 m/s` | `376.6 m/s` outbound node exited at `0.0 kN`; return leg trimmed `0.07° -> 0.00°` |
| Titan 2 S2 Deorbit (`151 -> 35 km`) | `88.4 m/s` (`88.2+0.2`) | `87.7 m/s` | `1,067 m/s` (landed) | `Pe 35.2 km`, `2.7 km` from `-73.80°` aim; `0 m/s` reentry trim; `1,770 Ox` onboard |

## 3. Anomalies & Workarounds
- **Super-synchronous Olympus phasing (`10:51:58–10:57:23`, `UT 360,910,751–360,915,887`):** MechJeb Rendezvous Autopilot plotted a `1.30`-orbit `437.5 × 115.2 km` transfer instead of phasing at `115 km`, costing `~490 m/s` (`~+410 m/s` vs direct Hohmann). Absorbed by S2 margin (`1,150 m/s` solo left).
- **Dark-side standoff & manual takeover (`10:56:33–10:59:35`, `UT 360,915,887–360,916,021`):** Final braking and closing to `122.7 m` (`3.6 m/s`) occurred in Kerbin's shadow (`EC 51,700 -> 43,586`). Operator detached (`KeyboardInterrupt`), waited for sunrise, separated `Odysseus 1`, and berthed to an open `1.25 m` Olympus port.
- **Docking Autopilot bounding-box RCS drain (`UT ~360,916,021–360,917,782`):** MechJeb Docking Autopilot burned `~635 MP` fighting the `40 m` + solar-wing bounding box until operator overrode Safe Distance.
- **Silent `376.6 m/s` burnoff skip (`11:11:21–11:11:39`, `UT 360,917,782–360,917,929`):** `phases.deorbit()` planned a `376.6 m/s` `10.0°` plane-change burnoff (`T-180s`), warped to `T-33s`, then exited `mp.executing_node` with `0.0 kN` thrust, `Inc 0.07°` unchanged, and node cleared. `execute_next_node()` only checked `rem_nodes` (empty), skipped `burn_started`, and returned `Ok`.
- **Heavy-booster reentry loads (`11:14:15–11:21:00`, `UT 360,931,259–360,931,900`):** Entering `~9.5 t` over target (`47.7 t` / `1,058 m/s` vs `400 m/s` target) produced `2.61 g` peak aero (`6.8 km`, `442 m/s`, `66.4 kPa` @ `11.6 km`), `11.08 g` post-chute peak (`7.85 g` in 1 Hz JSONL after `4×` drogues @ `4.98 km / 4,751 m radar / 314 m/s`), and `7.4 m/s` (`3.02 g`) touchdown. `4×` mains (`1.83 km / 1,646 m radar / 57 m/s`, full `980 m / 21 m/s`) and `ALR-500` legs (`1,478 m / 43.7 m/s`) held cleanly with zero damage.

## 4. Calibrated Constants & Follow-ups
- **Titan 2 S2 KSC recovery:** Target `(-0.05°, -74.60°)` -> planned `-73.73°`, post-trim `-74.05°` (`Pe 35.2 km`), actual **`(-0.0009°, -75.2044°)`** = **`6.85 km` WNW** of KSC (`1.15°` west of post-trim aim; `0 m/s` reentry trim).
- **Monopropellant:** `Titan 2 S2` spent `243 MP` in Run 1/separation (`750 -> 507`) and `106 MP` in Run 2 (`11` deorbit + `95` reentry -> `401/750` landed). `Odysseus 1` docking burned `~635 MP` (Olympus holds `21,172 / 25,960 MP` for top-off).
- **Odysseus 1 readiness:** Berthed at `Olympus Station` with untouched `~10,460 m/s` LH2 nuclear stage (`699,820 / 701,892 u` station LH2 total), ready for `Phoebe 4` delivery and `Artemis 4` Mun shakedown.

## 5. FSW, Mission & Pipeline Refinements
- **`fsw/maneuver.py` (`execute_next_node`):** Return `Failed` (not `Ok`) when `node_dv > 5.0` and `not burn_started`, catching silent MechJeb node deletion / zero-burn exits like the `376.6 m/s` burnoff.
- **`fsw/phases.py` (`_burn_off_excess_propellant`):** Check actual Δv/inclination change after the outbound leg before proceeding to the return leg and deorbit.
- **Large-vessel docking ops (`ksp-reference`):** For `> 30 m` / wide-wing ships berthing at `Olympus`, lower MechJeb Docking Autopilot Safe Distance override (or dock manually from `100 m`) and wait for orbital sunrise before final approach.
