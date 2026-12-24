# Prometheus 1 FT-1 — Post-Flight Debrief

## 1. Outcome & Cost
- **Result:** Failed touchdown — `489.1 m` miss from `KSC LZ-1 (West)` (`4.62 m/s` lateral contact at `81.0°` pitch -> hull tip-over destroying `3` middle `NR-51200` tanks + fuel; `0` crew lost). `1` handover (`Tipped`), `0` `--from` resumes; `1` script (`94` LOC), `125` telemetry samples, `8` events.
- **Window:** `Y33 D304 04:51:50` (`UT 301,013,510`) -> `Y33 D304 04:54:31` (`UT 301,013,672`), `161.6 s` (`128.3 s` liftoff to touchdown).
- **Craft:** `VAB/Prometheus 1 FT-1` (`157.52 t` wet / `102.93 t` dry, `37` parts, `1,545 m/s` pad KER Δv / `1,761 m/s` Vac; `7× cryoengine-fuji-1` on `ALR-50`, `4->3` active engines, `TWR 2.38`, `AF-50F` flaps).
- **Economy:** Pre-rollout `$4,411,335` -> Rollout `-$273,898` -> Clamps + surviving debris recovery `+$171,525` (`Funds $4,308,963`) -> **Net cost `$102,372`**.
- **Envelope & Touchdown:** Peak `3,309 m` alt (`3,241 m` radar vs `3,500 m` target), `13.15 kPa` Max-Q, `2.82 g`, `+169.1 / -149.6 m/s`. Touchdown `(+0.01701°, -74.74666°)` (`85.7 m` alt, `489.1 m` miss, `4.62 m/s`); settled tipped (`-0.7°` pitch, `0/750 MP`).

## 2. Planned vs Actual
| Phase | Planned / Nominal | Actual Δv | Residual | Notes |
|---|---|---:|---:|---|
| `CLIMB` (4 eng) | `120 m` vertical rise (`~100 m/s`) | `102 m/s` | `1,443 m/s` | Clean liftoff (`3,120 kN` thrust check, `rise=124 m`, `+58.8 m/s`) |
| `BOOST` (4 eng) | `~200 m/s` (`3.5 km` apex, `1.82 km` W) | `559 m/s` | `884 m/s` | Cartwheeled @ `156 m/s`; `~406 m/s` spent re-climbing to `2,471 m` MECO |
| `COAST` (0 eng) | Prograde -> tail-first `3,500 m` apex | `0 m/s` | `879 m/s` | Post-MECO tumble (`144.7°` Err); `AF-50F` forward flaps stabilized descent |
| `BRAKING` (3 eng) | ZEM/ZEV suicide burn to `LZ-1` | `343 m/s` | `536 m/s` | `Err 22–35°` with flaps open; `750 MP` drained; legs out `~280 m` radar |
| `TERMINAL` (3 eng) | Short flare `< 15 m` -> `1.5 m/s` TD | `268 m/s` | `268 m/s` | Entered `40 m` high; `26 s` hover at `0 m` bogus height; `4.62 m/s` tip-over |
| **Total Hop** | `~700–800 m/s` (`1,545 m/s` pad) | **`1,272 m/s`** | `268 m/s` | `~500+ m/s` lost to `BOOST` tumble + `26 s` premature `TERMINAL` hover |

## 3. Anomalies & Root Causes
1. **Waterfall `bounding_box()` inflation (`20:48:45`, `20:50:28–20:50:54`):** Reported `CoM-feet = 56.7 / 56.2 m` (true `~20 m`; `20.5 m` pad radar) because `ModuleWaterfallFX` `MainPlume` `fx-cylinder` extends `38.0 m` below `cryoengine-fuji-1` even at `0%` throttle. Engaged `TERMINAL` `~40 m` too high (`72.8 m` radar, `11.3 m` reported foot height) and clamped reported foot height to `0 m` for `26 s`.
2. **`BOOST` cartwheel (`20:48:57–20:49:17`):** `35%` `Fuji` gimbal (`1.05°`) + uncapped AoA at `156 m/s` (`13.15 kPa` q) + `alignment_gate` cutting throttle to `0%` at `29.1°` Err triggered a `162.3°` tumble and fall (`1,883 -> 1,561 m`, `-70.0 m/s`).
3. **Post-MECO cartwheel (`20:49:33–20:49:44`):** Late `BOOST` pitch kick (`Err 4.4°`) + upward `COAST` commanding vertical (`90°`) instead of surface prograde at `+171.3 m/s` (`11.1 kPa` q) tumbled to `144.7°` Err until `AF-50F` forward flaps deployed (`20:49:44`).
4. **`BRAKING` `489.1 m` miss & `750 MP` drain (`20:50:06–20:50:28`):** `AF-50F` flaps stayed open through `BRAKING` until `20:50:23` (`~187 m` radar), aero-locking the nose (`Err 22–35°`) while `v.control.rcs = True` exhausted all `750 MP`.
5. **`TERMINAL` bang-bang oscillation & tip-over (`20:50:28–20:50:54`):** `horiz_gain = 1.6` over-commanded tilt for a `65 m` booster with slow pitch inertia and `0 MP`, oscillating laterally (`16.3 -> 0.5 -> 14.7 -> 4.62 m/s` touchdown) until tipping over.

## 4. Calibrated Constants & Follow-ups
- **Measured geometry & margins:** True pad CoM-to-feet `~20.5 m` (Waterfall plume offset `+38.0 m`); `AF-50F` forward flaps stabilized tail-first coast from `144.7°` Err (`20:49:44–20:49:58`); `4->3` `Fuji` thrust (`3.67 -> 2.75 MN` SL) kept `268 m/s` Δv margin despite two tumbles and a `26 s` hover (`EC 99.7%`).
- **`fsw/booster.py` fixes (for `FT-1B`):** Exclude `ModuleWaterfallFX` parts from `bounding_box()` clearance math; cap `BOOST` AoA `<= 5°`, zero late lateral `dv_h`, and keep `>= 0.25` gimbal floor; hold surface prograde during upward `COAST`; stow `AF-50F` flaps on `BRAKING` ignition; disable RCS during powered burns; tune booster `TERMINAL` to `horiz_gain = 0.40` with vertical taper `< 8 m`.
- **VAB action (`FT-1B`):** Raise all `7× cryoengine-fuji-1` gimbal limits from `35%` to `100%` (`35%` remains for lightweight `2.5 m` cores only).
- **Docs:** Added Waterfall `bounding_box()` trap and `Fuji` gimbal guidance to `.agents/skills/ksp-reference/SKILL.md`.

## 5. FSW, Mission & Pipeline Refinements
- **Worked cleanly:** Thin `94`-LOC script, `PAD PREFLIGHT GO` (`verify_contract`), `4->3` symmetric engine selection, `>= 50%` thrust hold-down clamp release, `ALR-50` leg deployment (`20:50:20`), and `AF-50F` descent damping.
- **Promote into FSW/verification:** Add a pad sanity check in `fsw/booster.py` comparing computed `CoM-feet` against pad radar height (`> 5 m` mismatch aborts before clamp release) so hidden FX/mod collider meshes can never silently corrupt landing height again.
