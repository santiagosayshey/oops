# Olympus CRV-6 FT-2 — Post-Flight Debrief

## 1. Outcome & Cost
- **Result:** Full mission success (`0` crew, `0` aborts, `0` handovers). Reverted `Kronos 2` S2 (`4× Poodle`) launched `Olympus CRV-6` cleanly to `115.2 × 114.8 km` (`0.1°`), proved suborbital LES jettison (`66.4 km`), `4× Hummingbird` orbital maneuvering (`115 -> 150 -> 115 km`), daylight KSC-targeted reentry, subsonic drogue gating, simultaneous main/drogue cut, phased chute warp, and full KSC recovery of both capsule and `Kronos 2` S2. Flight logs: `olympus_crv6_ft1` run on updated `4× Poodle` craft (`491` samples, `34` events, `3` WebPs) + `olympus_crv6_ft2_kronos.py` (`440` samples, `19` events, `1` WebP).
- **Window:** Capsule `Y38 D133 05:12:36` (`UT 343,329,156.9`) -> `Y38 D134 00:36:08` (`UT 343,334,168.6`, **`1h 23m 32s` MET**, `15m 50s` wall `19:19:12–19:35:02`); `Kronos 2` S2 `UT 343,334,331.9` -> `343,349,635.8` (**`4h 15m 04s` MET**, `12m 20s` wall `19:37:59–19:50:19`).
- **Craft:** `VAB/Olympus CRV-6 FT-1` (`250.4 t` pad live / `251.41 t` offline, `65` parts, `5,818 m/s` live / `5,822 m/s` offline): `Kronos 2` (`S1` `nflv-engine-ar1c-1` + `S2` `4× liquidEngine2-2.v2`) + `14.86 t` `Olympus CRV-6` (`13.1 t` solo post-LES).
- **Economy:** Launch `-$145,652`, capsule recovery `+$18,206`, `Kronos 2` S2 KSC recovery `+$53,499` -> **`-$73,947` net cost**.
- **Capsule Reentry & Splashdown:** `(-0.0222°, -65.9405°)` **Water**, **`0.69 km`** (`688 m`) from offshore aimpoint `(-0.05°, -66.00°)` (`90.24 km` E of Launch Pad), **`5.9–6.0 m/s`** touchdown (`2.15 g` impact, `100%` EC, `12.1 t`). Entry (`Pe 24.2 km`): `2,137 m/s` (`M7.20`), `1,680 K` max skin (`27.8–21.3 km` blackout), **`2.77 g`** FSW (`2.75 g` JSONL at `21.0 km`) aero, `17.4 kPa` Max-Q, **`6.05 g`** FSW (`5.06 g` JSONL at `4.61 km`) post-chute peak.
- **`Kronos 2` S2 Recovery:** `(-0.0294°, -74.6159°)` **Shores** (KSC grounds), **`0.27 km`** (`273 m`) from KSC aimpoint `(-0.05°, -74.60°)` / **`0.94 km`** NW of Launch Pad, **`5.3 m/s`** touchdown (`2.37 g` impact, `98%` EC, `24.4 t` upright). Entry (`Pe 35.3 km`): `2,158 m/s` (`M7.28`), **`2.73 g`** aero (`16.0 km`), `31.8 kPa` Max-Q, no blackout, airbrakes `8.8 -> 4.8 km` (`errE=+0.05°`), **`5.18 g`** FSW (`5.06 g` JSONL at `4.11 km`) post-chute peak.

## 2. Planned vs Actual Δv
| Stage / Leg | Planned / Budget | Actual Δv | Residual | Notes |
|---|---:|---:|---:|---|
| Kronos 2 S1 Ascent | `2,377 SL / 2,627 Vac` | `~2,400 m/s` | `0 m/s` | `4,076 kN` liftoff, `20.5 kPa` Max-Q (`5.8 km`), `4.05 g` peak; clean sep `34.3 km` (`1,634 m/s`) |
| Kronos 2 S2 Orbit + LES | `~950 m/s` (`2,420` Vac) | `~700 m/s` | `1,724 m/s`* | MECO `54.7 km`, LES drop `66.4 km` (suborbital), `521.2 m/s` circ -> `115.2 × 114.8 km, 0.1°` |
| CRV-6 `4× Hummingbird` Test | `~55 m/s` (`904` Vac solo) | `52.6 m/s` | `844 m/s` | `26.1 m/s` (`150.0 × 114.9 km`) + `26.5 m/s` (`114.9 × 114.8 km`); `86 MP` used, steady attitude |
| CRV-6 KSC Daylight Deorbit | `~80 m/s` | `76.9 m/s` | `757 m/s` | `76.7 + 0.2 m/s` (`120 MP`) -> `Pe 24.2 km`, `56.8°` sun, `1.2 km` from aimpoint (`874 MP` left) |
| Kronos 2 S2 Burnoff + Deorbit | `~2,115 m/s` (`2,441` solo) | `2,112.6 m/s` | `328 m/s` Vac | `26.6°` sym plane change (`1,023.5 + 1,021.9 m/s` -> `395 m/s`) + `67.2 m/s` deorbit (`Pe 35.3 km`) |

*\*`1,724 m/s` Vac attached to CRV-6 (`58.4 t`); `2,441 m/s` Vac solo post-sep; `86 m/s` SL at touchdown (`201 LF / 245 Ox`).*

## 3. Anomalies & Workarounds
- None (`0` aborts, `0` handovers across both flights). Note: the operator launched the capsule via the `olympus_crv6_ft1` entry on the updated `4× Poodle` craft before switching to `olympus_crv6_ft2_kronos.py`; flight profile and telemetry matched `olympus_crv6_ft2.py`.

## 4. Calibrated Constants & Follow-ups
- **Subsonic drogue gate + simultaneous main/drogue cut (verified on both craft):**
  - **CRV-6 (`12.1 t`, `2D+3M`):** Vacuum pre-arm skipped cleanly (`SurfAntenna`); drogues armed at `5.0 km / 4,994 m` radar (`242 m/s`, `M0.75`, `6.05 g` FSW / `5.06 g` JSONL — down from `19.37 g` on FT-1), full deploy `2,489 m` (`70 m/s`, `1.68 g`); mains armed & `2/2` drogues cut (`81 ms`) at `1,991 m` (`42 m/s`, `2.29 g` snatch); main full deploy `990 m` (`17 m/s`, `1.23 g` -> `5.9–6.0 m/s`).
  - **`Kronos 2` S2 (`24.4 t`, `2D+4M`):** Drogues armed at `4.8 km / 4,703 m` radar (`193 m/s`, `M0.59`, `5.18 g` FSW / `5.06 g` JSONL); `4/4` mains armed & `2/2` drogues cut (`67 ms`) at `1,917 m` (`57 m/s`, `3.39 g` snatch); legs deployed `1,491 m` (`15.4 m/s`); main full deploy `994 m` (`15 m/s`, `1.18 g` -> `5.3 m/s`).
- **Phased chute physics warp (verified):** Both craft hit the exact target profile — `1x` snatch -> `3x` drogue cruise (`4.03–2.68 km` CRV-6; `3.92–1.92 km` S2) -> `1x` drogue full/main arm-cut -> `4x` main semi-deploy (`1.86–1.21 km` CRV-6; `1.42–1.22 km` S2) -> `1x` main full inflate -> `4x` terminal cruise (`881–22.8 m` CRV-6; `896–30.3 m` S2) -> `1x` final `~3–4 s` before touchdown.
- **Crew-rating clearance:** `Olympus CRV-6` + `Kronos 2` (`4× Poodle`) passed full orbital flight test and recovery with `<= 6.05 g` peak load; cleared for crewed `Olympus` lifeboat launches (`3×` 4-crew).

## 5. FSW, Mission & Pipeline Refinements
- None.
