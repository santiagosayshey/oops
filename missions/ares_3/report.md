# Ares 3 — Post-Flight Debrief

## 1. Outcome & Cost
- **Result:** Nominal uncrewed direct-return Duna sample-return mission (`0` crew, 100% hull intact, `10` Duna orbital + surface experiments recovered on Kerbin); completed `Land on Duna` and `Explore Duna (Probe)`. `1` abort (`duna_landing`), `1` script patch (`targeted=False`), `1` `--from` resume + `1` MC Take Control / Give Back (`r2`); `1` script (`161` LOC), `1,437` samples (`501 + 562 + 374`) and `62` events (`31 + 17 + 14`).
- **Window:** `Y29 D103 02:07` (`UT 259,855,672`) -> `Y31 D414 05:37` (`UT 284,989,030`), **`1,163.58` Kerbin days (`2.73` Kerbin years)** (`308.5 d` outbound/Duna ops, `522.4 d` `411 km` Duna wait, `332.5 d` return).
- **Craft:** `VAB/Ares 3` (`119.3 t` pad / `119.58 t` w/ clamps, `63` parts, `9,579 m/s` pad Vac / `9,728 m/s` offline): `Atlas 2` (`S1+S2`) + `9.14 t` `Ares 3` (`Terrier` descent + `Spark` ascent + `0.64 t` `HeatShield1` / `parachuteSingle` return capsule).
- **Economy & Science:** Launch `-$116,789` (`$2,735,128 -> $2,618,339`; `+$800` mid-flight recovery); `Land on Duna` `+$150,000` / `+12.0` sci / `+2.4` rep; `Explore Duna (Probe)` + capsule recovery `+$1,340,186` / `+338.0` sci / `+5.2` rep -> **`+$1.374M` net profit** (`-> $4,109,325`), **`+350.0` sci** (`2,070.3 -> 2,408.3` at recovery), **`+7.6` rep**.
- **Duna Landing:** `(+20.04°, +107.48°)` Highlands (`6,742 m` elevation, `76.9°` pitch / `13.1°` slope, `0.8 m/s` vertical touchdown); entry peaks `858 m/s` (Mach `4.60` @ `33.7 km`), `2.81 kPa` Max-Q (`15.0 km`), `2.75 g` chute inflation (`723 m` radar, `100.6 m/s`).
- **Kerbin Touchdown:** `(-8.92°, +145.36°)` Grasslands (**landed**, `324 m` alt, `1,458 km` from KSC, `5.6 m/s` under `parachuteSingle`). Direct `31.9 km` Pe entry peaks: `3,439 m/s` orbital / `3,255 m/s` surface (Mach `11.05` @ `58.3 km`), `1,033 K` root skin (`30.6 km`), `8.37 kPa` Max-Q (`30.8 km`), `3.75 g` aero peak (`33.4 km`; `3.78 g` chute opening @ `723 m` radar, `52 m/s`).

## 2. Planned vs Actual Δv
| Stage / Leg | Planned / Budget | Actual Δv | Residual | Notes |
|---|---:|---:|---:|---|
| Atlas 2 S1+S2 Ascent (`125 km`) | `3,650 m/s` min (`5,143` Vac) | `~3,330 m/s` | `1,856 m/s` (S2) | S1 sep `24.9 km` (`20.4 kPa` Max-Q); fairing `55.4 km` (`+45 m/s`); circ `193.0 m/s` |
| Atlas 2 S2 Duna Transfer | `<= 1,400 m/s` (`~1,150`) | `1,012.0 m/s` | `842 m/s` | `T-3.8 d` (`Y29 D107`); `842 m/s` S2 disposal reserve (`3 h` drift to `13.46 Mm`) |
| Ares 3 Descent Duna Capture | `<= 1,200 m/s` (`1,920` live) | `688.2 m/s` | `1,231 m/s` | `12.4` MCC + `1.6` Pe + `429.0` ell (`1,200 km`) + `15.3` inc + `229.9` circ (`70 km`) |
| Ares 3 Descent Duna Landing | `~400–600 m/s` | `460 m/s` (`+361`) | `410 m/s` | `27` deorbit + `352` retro + `80` flare; `+361 m/s` burned in aborted targeted pass |
| Ares 3 Ascent Duna Liftoff | `~1,500 m/s` (`2,507` live) | `1,543 m/s` | `964 m/s` | `6.74 km` pad -> `411.3 km` (`19.9°` inc); `1,410` boost + `133.1` circ (`0.91 kPa` q) |
| Ares 3 Ascent Kerbin Return | `<= 1,500 m/s` (`~650`) | `583.1 m/s` | `381 m/s` | `509.7` TEI (`Y31 D082`) + `72.3` Sun MCC + `1.1` Kerbin Pe (`31.9 km`); `18 LF / 22 Ox` left |

## 3. Anomalies & Workarounds
- **Ascent `4x` vs `2x` warp fight (`16:47:37–16:47:55` Kerbin & `17:18:42–17:19:12` Duna):** `ascent.py` `warp.hold(physics=3)` fought MechJeb `ascent.settings.autowarp = True` every loop, oscillating `2x <-> 3x` across both coasts and re-toggling on a `1.0 kN` Duna drag-makeup blip (`38.5 km`).
- **Duna `land_at_target` solver divergence (`17:02:29–17:05:39`):** From `70 km` equatorial orbit targeting `(+6.60°, +89.70°)`, MechJeb's atmospheric solver diverged during course correction (`24.4 -> 1,434.5 m/s` while burning `60 kN`), pushing Pe `-30.9 -> +3.5 km` and inclination `0.0° -> 20.3°` (`361 m/s` wasted). Operator paused KSP (`17:04:04`), detached (`17:05:39`), patched `targeted=False`, and resumed `--from duna_landing` (`17:10:54`).
- **Duna entry plasma blackout (`17:12:24–17:12:43`):** Signal ramped `95% -> 0%` across `26.2 -> 19.6 km` alt (`Mach 4.47 -> 3.78`, `q 0.86 -> 2.21 kPa`) and held `0%` through `18.0 km`. `requireSignalForControl` delayed Terrier retro ignition `~5.7 s` after warp dropped `4x -> 1x` (`18.7 km`) until link snapped back to `95%` at `17.8 km` (`Mach 3.47`, `59.8 kN` immediate burn); zero attitude loss (`aoa = 0.0°`).
- **Duna `RC.radial` `1/2` arming & Ascent Stage 3 staging (`17:13:24–17:15:23`):** `arm_parachutes('RC.radial')` logged `1/2` armed at `12.0 km` (`389 m/s`, async post-`ActionDeploy` lag; `land_on_body` saw both armed next tick). Because both `RC.radial` sat on the Ascent adapter (Stage 3) and deployed via kRPC rather than staging, Duna liftoff autostaging (`4 -> 3 -> 2`) triggered Stage 3 and armed a spare canopy; `mustGoDown=True` safely blocked climb deployment.
- **Mid-wait `r2` handover (`17:23:40–17:25:41`):** `218.2 d` into the `522.4 d` Duna return wait (`Y30 D204`), warp stepped `100,000x -> 10,000x`; operator used MC Take Control (`17:23:40`, `KeyboardInterrupt`) then Give Back (`_r2`, `--from kerbin_return`, `17:25:41`, `T-304.3 d` left). Identical `509.7 m/s` burn re-planned cleanly; the `19.9°` Duna inclination added a `72.3 m/s` Sun mid-course burn.

## 4. Calibrated Constants & Follow-ups
- **Duna chute-assisted landing baseline (`6.7 km` Highlands):** `RC.radial` (`2x 22.4 m` Nylon, `10 -> 1.2 km`) inflated at `799 -> 723 m` radar (`2.75 g` peak @ `100.6 m/s`), stabilizing vertical sink at **`25.9 m/s`** (`318 m` radar) before an **`80 m/s`** Terrier terminal flare (`290 m` -> touchdown). MechJeb began powered retro early (`17.8 km`, `352 m/s` burned) before chute inflation; total clean landing spend was **`460 m/s`** with `410 m/s` (`62 LF / 76 Ox`) left in Descent.
- **Kerbin `3.4 km/s` direct-entry baseline (`31.9 km` Pe):** `0.64 t` `1.25 m` capsule (`HeatShield1` `200` Ablator — remaining unlogged by recorder — + `parachuteSingle` `20.8 m` Nylon pre-armed at `118 km`) absorbed `3,439 m/s` orbital entry with `1,033 K` root skin peak (`< 2,000 K` limit), `8.37 kPa` Max-Q, `3.75 g` aero / `3.78 g` chute peak, and `5.6 m/s` landing. `32 km` Pe is flight-proven for direct Duna return (`381 m/s` unburned return margin jettisoned with Ascent stage).
- **Hardware & staging follow-ups:** Mount Duna landing chutes on the jettisoned Descent stage (never the Ascent stage) and remove spare canopies/stage icons above `EnginePlate1p5`; add a brief post-`ActionDeploy` settle sleep in `_arm_parachute()` so symmetry chutes report `2/2` cleanly.

## 5. FSW, Mission & Pipeline Refinements
- **Worked cleanly:** `161`-LOC phase-first script, `PAD PREFLIGHT GO` (`119.3 t`, `9,579 m/s`), `phases.approach()` (`72.3 m/s` Sun MCC + `1.1 m/s` Kerbin `31.9 km` Pe trim), `phases.reenter()` pre-separation chute arming (`1/1` armed at `118 km`, survived blackout), and `410 km` Ike-clear Duna parking orbit (`100,000x` warp).
- **Promote into FSW:**
  - Default `targeted=False` (`lg.land_somewhere()`) in `phases.land()` for atmospheric bodies (or Duna) when no explicit `(lat, lon)` is passed, eliminating MechJeb's atmospheric course-correction runaway.
  - Strip the manual `4x` coast physics-warp loop from `fsw/ascent.py` so MechJeb `ascent.settings.autowarp` owns ascent warp without `2x <-> 3x` contention (Rule 1).
  - Port `avoid_obstruction` sibling-moon/Ike SOI avoidance from `transfer_to_body()` / `moon_return()` to `interplanetary_transfer_to()` for safer Duna-system departures.
  - Keep `phases.approach()` and pre-separation `arm_parachutes()` in `phases.reenter()` as the standard interplanetary direct-entry pattern (`Athena 4` / crewed Duna return).
