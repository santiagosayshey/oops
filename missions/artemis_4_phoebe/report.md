# Artemis 4 Phoebe — Post-Flight Debrief

## 1. Outcome & Cost
- **Result:** Delivery and KSC booster recovery completed (`0` crew, `0` hull losses), interrupted by `1` unhandled kRPC crash at the end of `booster_deorbit` and finished cleanly via `--from booster_recovery`; `92` LOC script, `288` + `327` telemetry samples (`21` + `9` events).
- **Window:** `UT 360,975,042` -> `361,019,120` (`12 h 14.6 m` / `2.04` Kerbin days MET: `10.9 min` ascent, `7 h 12.9 min` `12.36`-orbit phasing rendezvous, `13.7 min` manual release/berthing, `4 h 16.6 min` solo burnoff + `229.4 min` daylight deorbit wait + deorbit, `19.4 min` Run 2 recovery).
- **Craft:** `VAB/Odysseus 4 Lander` (`262.7 t` pad, `4,603 m/s` Vac: `Kronos 2 S1` + `Kronos 2 S2` + `Phoebe 4` launched near-dry at `~24.1 t` separation mass).
- **Economy:** Launch rollout `-$320,909`, `Kronos 2 S2` land recovery `+$53,986` -> **`$266,923` net**.
- **End State:** `Phoebe 4` berthed nose-to-nose on `Odysseus 1` at `Olympus Station` (`152.0 × 150.3 km`, `0.07°` inc). `Kronos 2 S2` landed upright (`89.9°` pitch) at `(-0.0144°, -74.6262°)` (`Shores`, **`1.13 km` NW** of KSC pad / **`0.46 km` NW** of `(-0.05°, -74.60°)` target, `5.3 m/s` descent, `24.3 t`, `305 m/s` residual, `722/750 MP`).

## 2. Planned vs Actual Δv
| Stage / Leg | Planned / Budget | Actual Δv | Residual | Notes |
|---|---:|---:|---:|---|
| Kronos 2 S1 | `< 3,250 m/s` Vac cap | `~2,633 m/s` | `0 m/s` | Max-Q `20.5 kPa` @ `8.6 km`; suborbital sep `30.9 km` (`64.8 × -448.5 km`, `1,425 m/s`) |
| Kronos 2 S2 Ascent + Circ (`115 km`) | `~1,000–1,100 m/s` | `~1,054 m/s` | `957 m/s` (`1,137` tot) | Fairing `55.1 km` (`+42 m/s`); MECO `63.1 km`; circ `93.2 m/s` (`115.0 × 115.0 km`, `61.3 t`) |
| Olympus Rendezvous (`115 -> 150 km`) | `~55–80 m/s` direct | `55.2 m/s` | `902 m/s` (`1,665` solo) | Direct Hohmann after `12.36` phasing orbits; early standoff `69.3 m` (`0.23 m/s` relV) |
| Kronos 2 S2 Burnoff (solo) | `1,269.1 m/s` (`-> 400`) | `1,268.5 m/s` | `397 m/s` | Symmetric `16.8°` plane change (`633.8` out + `634.7` back -> `Inc 0.0°`) |
| Kronos 2 S2 Deorbit (`152 -> 35 km`) | `92.7 m/s` (`92.5+0.2`) | `92.6 m/s` | `304 m/s` | `Pe 35.2 km`, `1.0 km` from `-73.80°` aim; crashed post-trim (node-deletion race) |
| Kronos 2 S2 Recovery (Run 2) | `<= 50 m/s` trim cap | `0.0 m/s` | `305 m/s` (landed) | Aero guidance nulled `+0.64° -> +0.04°` (`-10°` AoA); `0` trim burns; `5.3 m/s` touchdown |

## 3. Anomalies & Workarounds
- **Post-deorbit trim crash (`22:57:36`, `UT 361,017,910`):** Immediately after MechJeb completed the `+0.2 m/s` Trajectories trim (`Pe 35.0 -> 35.2 km`), `execute_next_node()` raised `krpc.services.krpc.ObjectDestroyedException` (`The maneuver node no longer exists`). Confirmed root cause: TOCTOU race between `fsw/maneuver.py:352` (`v.control.nodes`) and `:353` (`active_nodes[0].remaining_delta_v`) when MechJeb deletes a short node inside `< 1` poll (`~1–20 ms`, present since baseline `c69abbd`). Workaround: resumed `--from booster_recovery` `43 s` later (`22:58:19`, `UT 361,017,954`); Run 2 landed cleanly with zero anomalies.
- **Pre-flight fixes already landed before rollout:** Split `KRONOS_2_S2` and `PHOEBE_4` identity markers in `fsw/specs.py` (both share `oops-alr-375`) and removed the inverted-payload drill clearance audit in `tools/inspect_craft.py`.

## 4. Calibrated Constants & Follow-ups
- **Kronos 2 S2 KSC recovery:** Planned `-73.71°` (`Pe 35.0 km`) -> trimmed `Pe 35.2 km` -> aero guidance (`-10.0°` peak AoA @ `52.9 km`, `0` airbrakes, `0 m/s` propulsive trim) nulled `errE +0.64° -> +0.04°` -> touchdown **`(-0.0144°, -74.6262°)`** (**`1.13 km` NW** of KSC pad, `0.46 km` NW of target).
- **Reentry & chute loads (Run 2):** Peak aero `2.70 g` & `31.44 kPa` @ `16.8 km` (`911 m/s`, `M 3.08`; `563 K` max skin temp @ `54.3 km`); `2× PRS-R2` drogues @ `4.8 km / 4,780 m` radar (`251 m/s`, `6.58 g` log / `7.92 g` 1 Hz JSONL peak @ `4,114 m` radar); `4× PRS-R2` mains @ `1.8 km / 1,782 m` radar (`57 m/s`, drogues cut cleanly, `2.55 g` JSONL peak); `ALR-37` legs @ `1,494 m` radar (`15.5 m/s`); full main inflation @ `989 m` radar (`15.0 m/s`) -> `5.3 m/s` touchdown (`2.34 g` contact spike).
- **Consumables & margins:** `Kronos 2 S2` spent `28 MP` total (`8` release + `7` burnoff/deorbit + `13` reentry -> `722/750` landed), min `97.9%` EC in Run 2, `305 m/s` spare LF/Ox landed (`186 LF / 227 Ox`).
- **Action item — `fsw/maneuver.py` node-deletion race:** Guard all four MechJeb node-read race sites (`:98-99`, `:353`, `:369`, `:411`) against `ObjectDestroyedException` (re-checking `v.control.nodes`) with unit regression tests in `tests/`.

## 5. FSW, Mission & Pipeline Refinements
- **`fsw/maneuver.py` (`ObjectDestroyedException` guard):** Fix the 4 identical TOCTOU node-deletion read sites (`:98-99`, `:353`, `:369`, `:411`) via a shared safe helper so ultra-short MechJeb burns (`0.1–0.5 m/s` trims) cannot crash a mission after completing cleanly.
- **Run 2 & pipeline:** `None` beyond the maneuver race fix — ascent, `55.2 m/s` Olympus rendezvous, symmetric `16.8°` burnoff, closed-loop aero guidance, staggered chutes, and `ALR-37` landing all executed cleanly on the first attempt.
