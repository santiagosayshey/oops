# Olympus F1 — Post-Flight Debrief

## 1. Outcome & Cost
- **Result:** Nominal uncrewed `Titan 2` launch delivering `Olympus M03+M02` (Core Hub + Forward Hab) to `150.2 × 150.2 km` (`0.09°` inc) LKO, followed by the first full orbital recovery of the `ALR-50` `Titan 2` upper stage (`0` crew, `0` aborts, `0` patches, `0` resumes, `100%` hull intact; `68`-LOC script, `872` samples, `30` events, `3` WebP photo ops).
- **Window:** `Y33 D305 02:03:51` (`UT 301,025,031`) -> `Y33 D305 04:52:11` (`UT 301,035,131`), **`168.3 min` (`2h 48m` game; `19m 47s` wall `04:17:51–04:37:38`)**.
- **Craft:** `VAB/Olympus M2_3` (`722.7 t` pad live / `726.0 t` offline w/ clamps, `121` parts, `4,739 m/s` live KER Vac / `4,583 m/s` offline). Released `Olympus M03+M02` (`83.0 t` mass delta; parked at `150.2 × 150.2 km`, `21,759/21,950 EC`, `2,995/3,000 MP`, `11,050` Snacks).
- **Economy:** Pad launch `-$398,792` (`$3,978,246 -> $3,579,454`), clamps `+$800`, S2 splashdown recovery `+$95,383` (`$3,580,254 -> $3,675,637`; **`95.3%`** KSP distance factor at `57.97 km` on `~$100.1k` recovered S2 value) -> **`$302,609` net spend** (station M03+M02 hardware + Titan 2 launch net of recovery).
- **Splashdown:** `(-0.0032°, -69.0229°)` Water (**splashed**), **`57.97 km`** from KSC (`-0.0972°, -74.5577°`; **`57.96 km` E / `+5.53°` lon**, `0.98 km` N), **`6.4 m/s`** steady sink (`5.8 m/s` water contact, `1.79 g` settle). Reentry peaks (`70 -> 8 km`): `2,203 m/s` surface / `2,391 m/s` orbital (`47.1 km`, Mach `7.42` @ `69.1 km`), **`509.2 K`** root skin (`19.3 km`), **`55.13 kPa`** Max-Q / **`2.74 g`** aero peak (`14.4 km`); **`20.64 g`** chute shock (`7.68 km`, `351 m/s`).

## 2. Planned vs Actual Δv
| Stage / Leg | Planned / Budget | Actual Δv | Residual | Notes |
|---|---:|---:|---:|---|
| Titan 2 S1+SRB (Stg 4+3) | `2,806 m/s` Vac (`2,492` SL) | Burned dry | `0 m/s` | Max-Q `20.8 kPa` (`6.3 km`); SRB sep `20.1 km` (`2.66 g`); S1 sep `49.6 km` (`1,585 m/s`) |
| Titan 2 S2 Ascent (`150 km`) | `~750–900 m/s` (`1,803` live) | `721 m/s` | `1,255 m/s` (`3,119` solo) | Fairing `55.1 km` (`+172 m/s`); `644` boost + `77` circ (`75.2` node); `56.6%` S2 prop left |
| Titan 2 S2 Excess Burnoff | `~2,900 m/s` (to `220` tgt) | `2,899 m/s` | `219 m/s` | 2 symmetric pairs: `±35.0°` (`1,308.0+1,304.9`) + `±3.8°` (`142.0+144.0`); `~41.4 t` dumped |
| Titan 2 S2 KSC Deorbit | `~92 m/s` (`150 -> 35 km`) | `92.3 m/s` | `126 m/s` Vac (`112` SL) | Orbit `+1` daylight (`71.8 min` warp); `Pe 35.0 km`, aim `-74.36°`; `13 MP` RCS used in entry |

## 3. Anomalies & Workarounds
- **Four-burn excess-fuel dump (`04:26:01–04:29:48`, `UT 301,026,649–301,029,072`):** Light `85.9 t` payload left solo S2 with `3,119 m/s` (`~42 t` spare `LH2/Ox`). `_burnoff_excess_dv()`'s `35°` cap required two symmetric plane-change pairs (`±35.0°` + `±3.8°`, `2,899 m/s` burned). Expected for F1's light stack; remaining 4 Titan 2 depot flights (`126–150 t`) will consume most S2 fuel during ascent.
- **`57.96 km` east ocean overshoot (`04:30:43–04:37:38`, `UT 301,033,659–301,035,131`):** `TITAN_2_S2.recoverable.target_lon_deg = -74.20°` aimed east of KSC's `-74.56°` shoreline (post-burn `Trajectories` aim `-74.36°`), and open-loop reentry drifted another **`+5.34°` (`55.9 km`) east** before chute arm (`-69.11°` at `8.0 km`, only `+0.09°` / `0.9 km` drift under chutes), splashing down over water instead of KSC land.
- **High-speed `8.0 km` chute shock (`20.64 g`) & slow `7.6 min` float (`04:34:03–04:37:38`, `UT 301,034,676–301,035,131`):** `arm_chutes_alt_km = 15.0` armed all `8/8` `PRS-R2` chutes at `8.00 km` (`447 m/s`, Mach `1.47`, `~0.20 atm` > `0.02/0.04 atm` `MinP`). All 4 drogues + 4 mains semi-deployed at once, causing a **`20.64 g`** opening spike (`447 -> 26.5 m/s` in `~5 s`) and a **`455 s` (`7.6 min` game / `3.6 min` wall)** float. In `fsw/reentry.py`, `max_deploy_alt` still counted already-deployed `2,500 m` drogues, stranding `2,713 -> 936 m` at `1x` warp for **`106 s` wall time** (and reverting a manual `2x` tap at `1,382 m`).

## 4. Calibrated Constants & Follow-ups
- **Touchdown & Recovery:** `(-0.0032°, -69.0229°)` Water, **`57.97 km`** from KSC (`57.96 km` E, `0.98 km` N), **`6.4 m/s`** steady sink (`5.8 m/s` contact), **`+$95,383`** (`95.3%` recovery factor).
- **Measured S2 Reentry Baseline (`39.4 t`, `Pe 35.0 km`, airbrakes stowed):** Peak root skin **`509.2 K`** (`19.3 km` — `691 K` below `1,200 K` `airbrake1` limit), Max-Q `55.13 kPa` / `2.74 g` aero (`14.4 km`), `13 MP` RCS consumed (`738 -> 725/750`), **`+5.34°` (`55.9 km`) east drift** vs `Trajectories`, `ALR-50` legs deployed cleanly under chutes (`2,485 m`, `19.7 m/s`).
- **Dynamic S2 landing targeting (before Flights 9–12):** Move `target_lon_deg` west onto KSC land (`<= -74.6°`) and add entry-interface RCS trim plus closed-loop `airbrake1` modulation against live `Trajectories` impact (`509 K` peak leaves ample thermal margin for aero steering) to recover upright on KSC grounds (`98%`).
- **Fast, gentle chute schedule (before Flights 9–12):** Drop `arm_chutes_alt_km` to **`4.5–5.0 km`**, lower VAB `Titan 2` `PRS-R2` full-deploy altitudes to **`1,200 m` drogue / `450–500 m` main**, and hold **`4x` physics warp** down to `~150 m` radar.
- **Burnoff expectation:** No burnoff rework needed for Flights 9–12 (`126–150 t` payloads leave minimal excess S2 fuel).

## 5. FSW, Mission & Pipeline Refinements
- **Worked cleanly:** `68`-LOC phase-first script, `PAD PREFLIGHT GO` (`722.7 t`, `4,739 m/s`, `stop_stage=2`), and the new `RecoverableCapable` pipeline (`phases.deorbit` burnoff + `phases.reenter` + under-chute `ALR-50` leg deploy + retained-stage `separate` guard) executed with zero aborts.
- **Fix in `fsw/reentry.py` & `fsw/specs.py` before Flight 9:**
  - Exclude already-`deployed` chutes from `max_deploy_alt` so multi-stage drogue/main descents do not stall at `1x` warp (`2,713 -> 936 m`), and hold `physics=3` (`4x`) down to `~150 m` radar once stabilized under chutes.
  - Add closed-loop `Trajectories` reentry guidance (entry-interface RCS trim + `airbrake1` drag modulation gated by skin temp `< 1,200 K`) and lower `TITAN_2_S2.recoverable.arm_chutes_alt_km` (`4.5–5.0 km`) + west-shifted `target_lon_deg`.
- **VAB follow-up:** Retune `Titan 2` `PRS-R2` chutes to `1,200 m` drogue / `450–500 m` main and disable crossfeed on station docking ports in future VAB stacks (runtime `arm_stage()` locked them safely, clearing `inspect_craft.py` warnings).
