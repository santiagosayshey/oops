# Helios 2 M1 — Post-Flight Debrief

## 1. Outcome & Cost
- **Result:** Nominal crewed dual-payload Kerbin service sortie (`2` crew safe: Pilot Podrod on `Helios 2`, 1-star Engineer Rodbree on `Payload 2`; `100%` carrier and capsule recovery; `3/3` contracts cleared). `0` aborts, `0` script patches, `1` manual `T/SAS` ridge climb (`Helios 2`); `3` scripts (`322` LOC: `78 + 144 + 100`), `1,939` samples (`1,088 + 682 + 169`), `72` events (`34 + 26 + 12`).
- **Window:** `Y33 D145 05:51` (`UT 297,582,716`) -> `Y33 D292 00:35` (`UT 300,738,906`), **`146.12` Kerbin days** (Carrier `0.15 d` / `54.7 min`; Payload 2 `92.23 d`; Payload 1 `53.72 d`).
- **Craft:** `SPH/Helios 2 M1` (`226.0 t` pad / `226.19 t` offline, `140` parts): `Helios 2` Mk4 SSTO (`214.22 t` solo spec, `4x CUTLASS`) + `2.11 t` `Payload 1` (`HECS2` + `Spark`, `1,750 m/s` live) + `9.15 t` `Payload 2` (`7.62 t` `Terrier` Service Module `2,826 m/s` live + `1.53 t` `Mk1 Pod` / `RC-001S` / `HeatShield1` / `RC.stack`).
- **Economy & Science:** Start `$4,109,325` (`Y33 D145 05:50`) -> advances `+$110,843` (`$4,220,168`) -> launch `-$334,664` (`$3,885,504`) -> `Helios 2` Runway 09 recovery `+$281,964` (`$4,167,468`, `84.3%` of launch) -> `0-4T8` radiator `+$109,190` -> `9549V` repair `+$40,000` -> Payload 2 capsule `+$2,814` (`$4,319,472`) -> Payload 1 sat `+$142,388` / `+10.0` sci -> **`+$352,535` net profit** (`-> $4,461,860`), **`+10.0` sci**.
- **Recoveries & Peaks:** `Helios 2` touched down KSC Runway 09 `(-0.049°, -74.655° -> -74.618°)` at `63.4 m/s` (`-0.3 m/s` sink, `89/89` parts; ascent `192.3 kPa` Max-Q / `1,764 K` skin; reentry `1,494 K` / `1.55 g`). `Payload 2` splashed down `(-18.02°, +17.29°)` Water at `2.6 m/s` after `3,387 m/s` surface (`3,212 m/s` orbital, Mach `11.72`) retrograde `32.0 km` entry (`2.91 g` aero, **`24.83 g`** drogue burn-off @ `30.15 km`, `13.90 g` main opening @ `590 m` radar / `29.37 kPa` Max-Q).

## 2. Planned vs Actual Δv
| Stage / Leg | Planned / Budget | Actual Δv / Fuel | Residual | Notes |
|---|---:|---:|---:|---|
| Helios 2 Ascent (`105 km` LKO) | `100 km` SSTO (`13,440 LF`) | `~8,705 LF` / `235.0` circ | `1,191 m/s` Vac | ClosedCycle @ `21.3 km` (`1,505 m/s`); MECO `39.2 km`; `105.0 x 104.7 km` (`0.1°`) |
| Helios 2 Deorbit & KSC 09 Return | `Pe 40 km`, aim `-73.5°` | `54.8 m/s` + `1,554 LF` | `2,434 LF` / `3,935 Ox` | `Pe 40.0 km` (aim `-74.07°`); `934 LF` burned in manual western ridge climb |
| Payload 2 -> `0-4T8` (`15.1°`) | `<= 1,750 m/s` (`2,826` live) | `1,335.6 m/s` | `1,487 m/s` (`1,506`*) | `832.0` Ap (`10.6 Mm`) + `50.9` inc + `323.9` Pe (`7.65 Mm`) + `128.8` rdv (`89.3 m`) |
| Payload 2 -> `9549V` (`157.7°`) | `<= 1,100 m/s` (`1,506` live) | `683.0 m/s` | `824 m/s` (`835`*) | `199.8` Ap (`70 Mm`) + `263.4` flip (`172.8°`) + `26.8` Pe + `119.8` Ap + `73.2` rdv (`96.5 m`) |
| Payload 2 Direct Kerbin Return | `<= 450 m/s` (`835` live) | `322.6 m/s` | `512 m/s` | Ap burn `16.85 Mm -> 32.0 km` Pe; `56 LF / 69 Ox` jettisoned with Service Module |
| Payload 1 Retrograde Sat (`match_orbit`) | `<= 1,620 m/s` (`1,750` live) | `1,218.9 m/s` | `528 m/s` | `903.6` Ap + `87.1` flip (`-156.21°`) + `222.4` circ + `3.8` Pe + `2.0` Ap (`0` manual trim) |

*\*Post-EVA radiator / repair-kit mass drop bumped Payload 2 remaining Δv by `+19` / `+11 m/s`.*

## 3. Anomalies & Workarounds
- **Helios 2 short reentry & western mountain ridge descent (`15:36:46–15:44:29`, `UT 297,585,042–297,585,638`):** Deorbit to `Pe 40.0 km` / Trajectories aim `-74.07°` decelerated early under `30°/20°/15°` AoA, exiting at `9,945 m` / `lon -89.16°` (`137.4 km` west of `ksc_09`). `land_spaceplane_at_ksc()` hardcoded `transit_alt_m=1800.0`, diving down to `1,802 m` (`448 m` radar) at `lon -82.62°` (`69.2 km` from `ksc_09`) ahead of the `4,855 m` western ridge (`min_agl_m=400` only inspects terrain directly below). Operator tapped `T/SAS` at `15:41:02` (`UT 297,585,474`), climbed over the ridge manually, and handed back at `15:44:29` (`17.9 km` to `ksc_09`, `lon -77.72°`, `1,698 m`, `260 m/s`) for a clean automated Runway 09 landing.
- **Payload 2 drogue burn-off & crew G-LOC (`16:21:30–16:24:05`, `UT 299,578,107–299,578,386`):** `phases.reenter()` pre-armed `RC.stack` at `118.6 km` before Service Module drop, while `RC.stack`'s `16.6 m` Kevlar drogue had `MinP=False` / `30,000 m` trigger. At `30.47 -> 30.15 km` (`29,866 m` radar, `2,401 -> 2,120 m/s`), the drogue deployed in plasma and burned off (`chutes=cut`), spiking **`24.83 g`** and `927.5 K` root skin and G-LOC'ing 1-star Engineer Rodbree. Upright `RC-001S` held attitude through the descent, and the pre-armed `70.0 m` Nylon main chute opened directly from `233 m/s` at `708 m` radar (`13.90 g` opening shock) for a safe `2.6 m/s` splashdown.
- **Payload 1 moon-SOI clear warps (`16:26:01–16:27:33`, `UT 299,578,567–299,610,658`):** `avoid_obstruction=True` caught `3x` Minmus and `1x` Mun SOI clips on the `47.6 Mm` Ap raise (`4x 2.18 h` auto-warps), then executed cleanly. Minor prompt defect: `payload_2_service.py` named "Bill" instead of generic "Engineer".

## 4. Calibrated Constants & Follow-ups
- **`Helios 2` KSC deorbit aimpoint:** With `Pe 40 km` and `30°/20°/15°/5°` AoA, `target_lon_deg=-73.5°` fell `14.5°` west of KSC (`lon -89.16°` at `10 km`); shift `HELIOS_2.reentry.target_lon_deg` eastward (`~-62°`, verify next sortie) and keep `>= 5,500 m` cruise altitude west of `lon -78.5°`.
- **Retrograde crewed entry & `RC.stack` limits:** Retrograde `16.85 Mm` return hits `3,387 m/s` surface (`+175 m/s` Kerbin rotation). Target **`Pe 36–38 km`** for non-Pilot crewed pods, configure `RC.stack` drogues with `minPressure` or `<= 8–10 km` pre-deploy (never `30 km` pre-armed above plasma), and keep `RC-001S` backup control on single-Engineer/Scientist pods.
- **`phases.match_orbit()` baseline (1st flight):** Zero manual trim needed on a `156.2°` retrograde high-Kerbin orbit — delivered `46,289 x 50,414 km` (`+0 / +1 km`), INC `+0.08°`, LAN `+0.72°` (auto-flipped `+156.21° -> -156.21°`, fixing a `179.2°` LAN error), LPE `+1.67°` for `1,218.9 m/s` (`528 m/s` left).

## 5. FSW, Mission & Pipeline Refinements
- **Worked cleanly:** `Helios 2` heavy `226.0 t` SSTO ascent (`1,191 m/s` LKO margin), instant `T/SAS` takeover & automated resume, bi-elliptic `70 Mm` `172.8°` plane flip (`263.4 m/s`), `avoid_obstruction` `4x` moon-SOI avoidance, and `phases.match_orbit()` LAN sign guard + LPE shaping (`0` manual trims).
- **Promote into FSW / Pre-Flight Lint:**
  - `fsw/spaceplane.py`: raise `land_spaceplane_at_ksc()` `transit_alt_m` to `5,500 m` whenever handing off west of `lon -78.5°` (or add a terrain-ridge floor until east of `-78.5°`), and shift `HELIOS_2.reentry.target_lon_deg` east of `-73.5°`.
  - `tools/inspect_craft.py` / `phases.reenter()`: flag `RealChute` drogues with `preDeploymentAltitude > 12,000 m` and `minPressure=False` as a pre-flight warning when paired with orbital pre-arming, and avoid pre-arming `> 15 km` drogues above plasma.
  - Keep handover prompts role-based (`EVA Engineer`) rather than hardcoding crew names.
