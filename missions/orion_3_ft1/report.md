# Orion 3 FT-1 — Post-Flight Debrief

## 1. Outcome & Cost
- **Result:** Nominal uncrewed Minmus LOR flight test (`0` crew, `0` aborts, `0` script patches, `0` `--from` resumes); `2` scripts (`140` + `76` LOC), `853` + `465` telemetry samples (`45` + `18` events).
- **Window:** `Y28 D044 05:03` (`UT 249,390,206`) -> `Y28 D070 05:42` (`UT 249,954,132`), `26.11` Kerbin days (`4.44 h` Phoebe solo).
- **Craft:** `VAB/Orion 3 FT-1` (`279.7 t` pad, `115` parts: `Kronos 1` + `Athena 3` + `Phoebe 3`).
- **Economy & Science:** Launch `-$210,786` (`$2,928,588 -> $2,717,802`), recovery `+$16,527` + `+$800` mid-flight -> **`~$193.5k` net**; science **`+44.0`** (`164.8 -> 208.8`).
- **Splashdown:** `(-0.02°, -63.16°)` open eastern ocean (`5.5 m/s`, peak `1,205 K` / `12.5 kPa` / `3.75 g`); **`119.4 km` E** of KSC (`-0.10°, -74.56°`), **`29.8 km` E** of `-66.00°` target, **`6.5 km` W** of post-burn aimpoint (`-62.54°`; `10.8 km` W of planned `-62.13°`).

## 2. Planned vs Actual Δv
| Stage / Leg | Planned / Budget | Actual Δv | Residual | Notes |
|---|---:|---:|---:|---|
| Kronos S1+S2 Ascent (`100 km`) | `3,650 m/s` LV (`4,391` Vac) | `~3,360 m/s` | `1,146 m/s` (S2) | S1 dry `29 km`; fairing `55.1` / LES `60.1 km`; circ `51.6 m/s` |
| Kronos S2 Minmus TMI | `<= 1,150 m/s` (`~910`) | `908.2 m/s` | `236 m/s` | `910 m/s` KER drop; `> 120 m/s` disposal reserve |
| Athena 3 Minmus Cap (stacked) | `<= 450 m/s` (`~190`) | `185.2 m/s` | `705 m/s` | `3.6` trim + `2.8` Pe + `133.4` ell + `4.7` inc + `40.7` circ |
| Athena 3 Minmus Return (solo) | `<= 260 m/s` (`~160`) | `159.6 m/s` | `1,970 m/s` | `45 km` Minmus -> `122 km` Kerbin Pe target |
| Athena 3 Kerbin Cap (`394 km`) | `~956 m/s` (`122 km` nom) | `990.0 m/s` | `980 m/s` | `134.4` ell (`7.74 Mm`) + `220.8` inc (`19.2°`) + `634.8` circ |
| Athena 3 Kerbin Deorbit | `~82 m/s` (`122 -> 24 km`) | `229.6 m/s` | `750 m/s` | `394 -> 24 km` Pe (`~+182 m/s` total Mun cap+deorbit tax) |
| Phoebe 3 Descent Land + Hop | `~250` + `169 m/s` ideal | `251` + `195 m/s` | `1,646 m/s` | Site 1 `145 m` miss; `16.6 km` hop `4.3 m` miss (`+15%` ideal) |
| Phoebe 3 Ascent + Rendezvous | `~230` + `~50 m/s` | `226` + `45 m/s` | `1,722 m/s` | `149.4` boost + `76.2` circ; `26` inc + `19` Hohmann (`87 m`) |

## 3. Anomalies & Workarounds
- **Mun SOI photobomb (`13:44:24`, `Y28 D068 02:45`):** `moon_return()` lacks sibling-moon avoidance (`avoid_obstruction`); return clipped Mun (`1.11 Mm` Pe, `104.5°` inc), shifting Kerbin arrival `122 -> 394.2 km` Pe and `11.2° -> 18.4°` inc (`~+182 m/s` extra capture+deorbit). Absorbed on Athena 3's `1,970 m/s` margin.
- **RCS left ON after T&D (`13:21:31–13:27:29`):** Operator left RCS active after manual docking; `minmus_capture` slews burned `43 MP` (`140 -> 97/190`). Manual RCS-off before return held Athena 3 at `67/160 MP` through reentry.
- **Kronos S2 disposal warp (`13:14:03–13:21:30`):** Minor transposition fumble + S2 disposal warp (`+5h 38m`; `+5h 59m` step gap) drifted Orion 3 to `16.61 Mm` altitude before `minmus_capture`; mid-course trim (`3.6 m/s`) recovered Minmus Pe cleanly.
- **Phoebe 3 `EP-18` UI fuel-bar quirk (`13:35:21`):** Stock/KER HUD showed an empty ascent fuel bar across `EnginePlate1p5` prior to separation; `phases.liftoff()` + Tsiolkovsky fallback decoupled `EP-18` and flew ascent nominally (`1,993 m/s` live post-sep).
- **Steeper `394 km` reentry bias mismatch (`13:49:10–13:53:31`):** LKO-calibrated `+3.88°` bias overcompensated on the steeper `394 -> 24 km` entry (actual westward shift was `0.62°` from `-62.54°` post-burn aim), placing splashdown `2.84°` (`29.8 km`) east of `-66.00°` in open ocean. Brief `RealChute` `0/1 armed` warning at `14.9 km` (`13:52:12`) self-cleared `2 s` later.

## 4. Calibrated Constants & Follow-ups
- **Athena 3 `sm_sep_bias_deg` (`394 km` entry point):** Applied **`+3.88°`** (`2.02 / 6.46 t` live Service Module prop on `2.0°–8.0°` curve) -> planned `(+0.00°, -62.13°)`, post-burn `(+0.00°, -62.54°)`, actual **`(-0.02°, -63.16°)`**. Measured westward shift from `394 km` / Pe `24 km`: **`0.62°`** vs post-burn aim (`1.03°` vs planned) — retain `2.0°–8.0°` for `100–122 km` LKO returns; steeper entries shift `< 1°`.
- **End-of-phase propellant & MP margins:** Kronos S2 `236 m/s` at T&D; Phoebe 3 Descent `1,646 m/s` (`LF 955 / Ox 1,167`); Phoebe 3 Ascent `1,722 m/s` (`LF 246 / Ox 300`, `MP 25/30`); Athena 3 Service Module `750 m/s` (`Ox 249`, `~1.51 t` prop) and `67/160 MP` at separation.
- **FSW follow-ups:** Auto-disable `control.rcs = False` in `phases.arm_stage()`; port `avoid_obstruction` Mun dodge to `maneuver.moon_return()`; allow `4x` physics warp on post-MECO `< 70 km` coast (`throttle == 0`); add ascent pitch/roll/milestone logs and optional `turn_start_vel` on `LaunchCapable`.
- **MC V5 & mod follow-ups:** Add parameterized child-script launch handoff (`next_script` / `--vessel` new-tab button in MC V5); evaluate lightweight HUD mods (`Speed Unit Annex`, `NavHud`) next session.

## 5. FSW, Mission & Pipeline Refinements
- **Worked cleanly:** Thin phase-first scripts (`140` + `76` LOC) + `PAD PREFLIGHT GO` (`279.7 t`, `6,830 m/s` Vac, `stop_stage=6`) flew end-to-end with zero aborts; elliptical capture (`45 × 600 km`), `hopper.py` (`4.3 m` miss), and FITH `EP-18` ascent all worked first try.
- **Promote into FSW/ops:**
  - `phases.separate()` default prompt: specify instant `< 25 km` Kerbin Pe retrograde burn or MechJeb Fine Tune `-15 km` Pe cue to prevent multi-hour disposal warps; evaluate LKO transposition & docking (Phoebe bolted to Kronos S2) as a calmer option.
  - `phases.arm_stage()` auto RCS-off and `moon_return()` Mun-SOI check remove the two mission consumables drains (`43 MP` and `~182 m/s`).
  - MC V5 child-script launch button (`next_script` / `--vessel`) eliminates manual tab switching on multi-vessel handovers.
- **Prune dead non-happy-path guards:** Remove unused `LanderCapable.ascent_floor_dv_ms` (`600.0` in `fsw/specs.py`, unread by `fsw/phases.py`) and keep speculative single-hop floor checks out of Gen-2 phase logic.
