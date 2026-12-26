# Olympus CRV-6 Crew Commissioning (Flights 1 & 2) — Post-Flight Debrief

## 1. Outcome & Cost
- **Result:** Full 2-flight commissioning success (`12` crew delivered, `2` `Olympus CRV-6` lifeboats docked to `Olympus Station`, `0` aborts, `0` unplanned handovers). Both `Kronos 2` (`4× Poodle`) second stages returned upright to KSC grounds. Station commissioning completed on Flight 2 handover (`Mercury` centrifuge deployed, `Delphi` lab `4/4`, `Astrolabe` `2/2`, all `7` rookies promoted to `1★`, `+79.5` science banked).
- **Flight 1 (`21:48:10`, `6` crew — Virdock, Derald, Lagergee, Lanzon, Trimin, Rodin):** `Y38 D135 05:11:52` (`UT 343,372,312.5`) -> `Y38 D136 04:58:38` (`UT 343,393,118.5`, **`5h 46m 46s` MET**, `22m 55s` wall, `2m 17s` docking handover). Telemetry: `617` samples, `35` events, `4` WebPs.
- **Flight 2 (`22:24:03`, `6` crew — Berford, Sivey, Doodry, Leested, Hadrim, Fredkin):** `Y38 D137 00:08:35` (`UT 343,397,315.1`) -> `Y38 D137 05:00:07` (`UT 343,414,807.0`, **`4h 51m 32s` MET**, `47m 23s` wall, `25m 57s` docking/commissioning handover). Telemetry: `633` samples, `34` events, `4` WebPs.
- **Craft:** `VAB/Olympus CRV-6` (`250.9 t` live pad / `251.41 t` offline, `65` parts, `5,749 m/s` live / `5,822 m/s` offline): `Kronos 2` (`S1` `nflv-engine-ar1c-1` + `S2` `4× liquidEngine2-2.v2`) + `14.86 t` `Olympus CRV-6` (`6` crew).
- **Economy:** F1 launch `-$145,862` + `Kronos 2` S2 Runway recovery `+$54,501` = **`-$91,361`**; F2 launch `-$145,862` + `Kronos 2` S2 KSC recovery `+$53,430` = **`-$92,432`** -> **`-$183,793` combined net cost**.
- **`Kronos 2` S2 Recoveries (`Pe 35.2 km`, `24.0 t`, `97.9%` EC, `5.2 m/s` / `1.0 g` upright touchdown):**
  - **F1:** `(-0.0448°, -74.6094°)` Runway (`Shores`), **`0.11 km`** (`112 m`) from aimpoint `(-0.05°, -74.60°)` / **`0.77 km`** NW of Pad. Entry `2,189 m/s` (`M7.41`), `2.70 g` FSW (`2.71 g` JSONL) aero, `30.8 kPa` Max-Q, airbrakes `8.3 -> 4.8 km` (`errE=+0.05°`), **`5.30 g`** FSW (`4.40 g` JSONL) post-chute peak.
  - **F2:** `(-0.0128°, -74.6213°)` KSC grounds (`Shores`), **`0.45 km`** (`449 m`) from aimpoint / **`1.11 km`** NW of Pad. Entry `2,189 m/s` (`M7.41`), `2.71 g` aero, `30.7 kPa` Max-Q, airbrakes stowed (`errE=+0.05°` at `6.0 km`), **`6.48 g`** FSW (`7.00 g` JSONL) post-chute peak.

## 2. Planned vs Actual Δv
| Stage / Leg | Planned / Budget | Actual Δv (F1 / F2) | Residual (F1 / F2) | Notes |
|---|---:|---:|---:|---|
| Kronos 2 S1 Ascent | `2,377 SL / 2,627 Vac` | `~2,400 / ~2,400 m/s` | `0 / 0 m/s` | `4,076 kN` liftoff, `20.5 kPa` Max-Q (`6.1 km`), `4.19 / 4.18 g`; sep `33.8 / 34.1 km` |
| Kronos 2 S2 Orbit + LES | `~950 m/s` (`2,420` Vac) | `~700 / ~700 m/s` | `1,683 / 1,683 m/s`* | MECO `49.9 / 49.4 km`, LES drop `60.8 / 61.0 km`, `512.6 / 513.0 m/s` circ -> `115.2 × 114.8 km` |
| Olympus Rendezvous (`115->150`) | `~60–100 m/s` | `50 / 618 m/s` | `1,633 / 1,065 m/s` | F1 `6.98` orbits -> `79.9 m` (`0.14 m/s`); F2 `4.12` orbits raised `Ap 558.8 km` -> `96.3 m` (`0.23 m/s`) |
| Solo S2 Burnoff + Deorbit | `~2,050 / ~1,280 m/s` | `2,063.3 / 1,288.5 m/s` | `300 / 303 m/s` Vac | F1 `26.2°` sym (`984.8+987.4`) + `91.1 m/s`; F2 `15.8°` sym (`597.7+599.4`) + `91.4 m/s` (`Pe 35.2 km`) |

*\*`1,683 m/s` S2 attached (`58.6 t`, `2,442/2,441 m/s` stack incl. CRV-6); `2,363 / 1,590 m/s` solo S2 post-release; `181/221` (F1) & `183/224` (F2) LF/Ox left at landing.*

## 3. Anomalies & Workarounds
- **Flight 2 high-Ap rendezvous phasing (`558.8 km`):** Starting `533.6 km` from `Olympus`, MechJeb Rendezvous Autopilot (`max_phasing_orbits=21`) planned an intercept after `4.12` orbits by raising `Ap` to `558.8 km`, costing `618 m/s` (`+568 m/s` over F1's `50 m/s` direct Hohmann transfer) and `29 MP` (vs `17 MP` on F1). Zero mission impact thanks to `Kronos 2` S2 margin (reduced subsequent burnoff from `26.2°` to `15.8°`), but notable for tighter-margin rendezvous craft.
- **Flight 2 airbrakes stayed stowed during S2 reentry:** Unlike F1 (`8.3 -> 4.8 km`), F2's `errE` remained `+0.05°` without tripping the airbrake deploy threshold, so drogues armed at `244 m/s` (`M0.74`, `6.48 g` FSW / `7.00 g` JSONL) instead of F1's `196 m/s` (`M0.60`, `5.30 g` FSW / `4.40 g` JSONL). Landing stayed tight (`0.45 km` from aimpoint, safe structure).

## 4. Calibrated Constants & Follow-ups
- **`Kronos 2` (`4× Poodle`) operational envelope confirmed across 3 consecutive recoveries (FT-2 + F1 + F2):**
  - Repeatable KSC precision: `0.27 km` (FT-2), `0.11 km` (F1 Runway), `0.45 km` (F2 KSC) from `(-0.05°, -74.60°)` with `Pe 35.2–35.3 km`, `0.2 m/s` post-deorbit Trajectories trim, and `400 m/s` burnoff target (`~300 m/s` residual Vac at touchdown).
  - Staggered chutes + phased physics warp nominal on both flights: `2D` at `4,767 / 4,844 m` radar (`196 / 244 m/s`), `4M` + `2D` cut at `1,809 / 1,864 m` (`56 / 57 m/s`), legs at `1,493 / 1,497 m` (`15.2 / 15.6 m/s`), full inflation at `989–998 / 993 m`, `3x -> 1x -> 4x -> 1x -> 4x -> 1x` warp schedule.
- **Follow-up:** `Olympus Station` is now fully staffed (`12` crew, `2×` 6-seat CRV-6 lifeboats docked) and cleared for routine station operations and orbital vehicle assembly.

## 5. FSW, Mission & Pipeline Refinements
- **Rendezvous phasing watch item (`fsw/rendezvous.py`):** If tighter-margin tugs or crew vehicles exhibit MechJeb `RendezvousAutopilot` high-Ap phasing excursions like Flight 2 (`558.8 km`, `618 m/s` for a `35 km` altitude step), consider capping phasing altitude or pre-phasing in `fsw/rendezvous.py` before engaging MechJeb intercept.
