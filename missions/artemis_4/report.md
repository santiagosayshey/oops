# Artemis 4 — Post-Flight Debrief

## 1. Outcome & Cost
- **Result:** Full Mun 12-biome orbital, surface, ISRU mining & SCANsat campaign completed (`4/4` crew — Jeb, Val, Bill, Bob — returned safely to `Olympus Station` at `151.7 × 150.5 km`; `0` hull losses, `100%` intact); `6` Odysseus runs (`845` samples / `62` events) + `4` Phoebe runs (`3,057` samples / `117` events).
- **Window:** `UT 361,027,866` -> `363,300,115` (`631.2 h` / `105.2` Kerbin days MET: `10.1 h` Mun transit/polar capture, `38.2 h` orbital sweeps, `106.3 h` / `17.7 d` Phoebe surface tour, `380.2 h` / `63.4 d` 240 km SCANsat mapping, `29.4 h` / `4.9 d` return & Olympus rendezvous).
- **Science:** `11/11` orbital subjects in Odysseus 1's two boxes + `121/121` surface subjects across `12/12` Mun biomes in Phoebe 4's two boxes (`264` stored total; `~4,400` direct Kerbin return + `~15,000–20,000` lab duplicate value) + `+84.8` science from `240 km` 5-scanner SCANsat mapping.
- **Economy & Propellant:** `$0` launch cost (assembled at Olympus). Odysseus 1 burned `3,510 m/s` Stage-3 Δv (`~16.6 t` / `~54%` of `~30.9 t` LH2: `2,858 m/s` / `~13.6 t` / `~44%` LH2 through Kerbin `115 km` capture + `653 m/s` / `~3.0 t` LH2 on MechJeb's super-synchronous Olympus rendezvous), returning with `3,575 m/s` Stage-3 (`4,038 m/s` total, `1,628/1,850 MP`). Phoebe 4 self-refueled on Mun and returned with `1,557 m/s` (`1,210 LF / 1,479 Ox`, `289/350 MP`).

## 2. Planned vs Actual Δv
| Craft / Leg | Planned / Budget | Actual Δv | Residual | Notes |
|---|---:|---:|---:|---|
| Odysseus 1: Mun Transfer | `~830 m/s` | `810.2 m/s` | `5,936 m/s` Stg 3 | `140.0 t` stacked post-burn (`6,744 m/s` start) |
| Odysseus 1: Mun Polar Capture (`80 km, 88°`) | `~350–700 m/s` | `608.1 m/s` | `5,328 m/s` Stg 3 | `15.2` MCC + `13.2` Pe + `138.8` ell + `336.5` flip + `104.4` circ |
| Odysseus 1: Orbit Shifts (`80->40->240 km`) | `<= 300 m/s` cap | `171.9 m/s` | `~5,496 m/s` Stg 3 | `39.1 m/s` (`80->40`) + `132.8 m/s` (`40->240` post-Phoebe) |
| Odysseus 1: Mun Polar Return (`240 km`) | `~300–380 m/s` | `346.6 m/s` | `5,149 m/s` Stg 3 | Auto-aligned on check `6/15` (`<= 380 m/s` threshold) |
| Odysseus 1: Kerbin Capture (`115 km, 0°`) | `~900–1,000 m/s` | `920.8 m/s` | `4,228 m/s` Stg 3 | `198.3` (`3 Mm` ell) + `74.1` (`2.9°->0°`) + `648.4` circ |
| Odysseus 1: Olympus Rendezvous (`115->150`) | `~60–80 m/s` direct | `652.8 m/s` | `3,575 m/s` Stg 3 | MechJeb flew `588.2 × 116.2 km` ellipse; `38.7 m` standoff (`0.14 m/s`) |
| Phoebe 4: Stop 1 Landing (`Twin Craters`) | `650 m/s` | `856 m/s` | `1,556 m/s` | `40 km` polar deorbit + plane trim; `0.11 m/s` settle (`76.8°` pitch) |
| Phoebe 4: 11 Route Hops (+2 extra hops) | `11,502 m/s` (11) | `10,054 m/s` (`11,470` tot) | `804–1,875 m/s` | `13` hops / `1,778.2 km` incl. `990` `stop_02b` + `426` Stop 9 resume |
| Phoebe 4: Stop 12 Liftoff + Rendezvous | `650 m/s` | `742 m/s` | `1,557 m/s` | `707 m/s` to `25 km` polar (`86.2°`) + `35 m/s` rdv (`89.4 m`, `0.37 m/s`) |

## 3. Anomalies & Workarounds
- **`mun_transfer` station guard abort (`23:46:13`, `UT 361,027,785`):** `require_vessel(forbid_station=True)` aborted because KSP typed `Odysseus 1` as `station`. Fix: set `forbid_station=False`.
- **Omitted mothership payloads (`00:10–00:51`):** Initial Odysseus script omitted `5×` SCANsat scanners, CRANE (`fftParticleDetector`), and lab telescope. Workaround: added `start_scansat()`, `mun_scansat_mapping` (`240 km`), CRANE/Magnetometer calls, and mandatory payload-part reconciliation to `oops-delegation`.
- **Slow constant-warp sweeps (`00:11–00:55`):** Constant-warp orbital sweep paced at `~35 min`/altitude. Fix: upgraded live to pure-Python predictive ground-track `warp_to` sweep in `fsw/science.py` (`~6 min`/17-biome Mun sweep).
- **`copies=2` sensor leftovers & telescope ID (`00:51–01:05`):** `copies=2` left uncollected duplicate high-space data on CRANE/Magnetometer (`has_data=True`), causing low-space CRANE to be skipped; `sspx-lab-5-1` is MM-patched to stock `infraredTelescope` (`InSpaceHigh` only, not `sspxTelescopeObservation`).
- **SystemHeat Loop 0 cross-dock meltdown (`~01:20–03:07`):** `Phoebe 4`'s `MX-0` reactor (`750 K`) sat on default `Loop 0`, merging with `Odysseus 1`'s `1,400 K` Emancipator `Loop 0` and melting core integrity to `0%`. Workaround: moved Phoebe 4 reactor + `4×` radiators to `Loop 2` and restored integrity in `persistent.sfs`. Post-restart `--from stop_09_polar_crater` then flew an unintended `0.02 km` / `426 m/s` in-place hop (refueled cleanly).
- **Hidden loop steps & missing EVA duplicate (`01:50–02:01`):** Loop-generated `mission.step(step_name)` was invisible to Mission Control's AST Resume dropdown. Fix: unrolled literal steps and added `stop_02b_twin_craters_eva` (`990 m/s`) to recover 1 missing `Twin Craters EVA Report` duplicate.
- **Super-synchronous Olympus phasing (`04:35–04:43`, `UT 363,297,068`):** MechJeb Rendezvous Autopilot plotted a `588.2 × 116.2 km` phasing ellipse (`652.8 m/s`, `+~580 m/s` over direct Hohmann), repeating the delivery-flight pattern; absorbed by LH2 reserve.

## 4. Calibrated Constants & Follow-ups
- **`fsw/hopper.py` Mun accuracy (`13` hops, `1,778.2 km`):** Miss `2.9–7.7 m` (mean **`5.8 m`**), touchdown `0.19–0.61 m/s` (mean **`0.36 m/s`**), settled pitch `63.3°–88.4°` (`Canyons` steepest at `63.3°`, `3.3 km` floor); 11 nominal route hops beat planned Δv by **`-12.6%`** (`10,054` vs `11,502 m/s`).
- **Predictive orbital sweep (`fsw/science.py`):** `5m 50s` at `80 km` (`16/17` covered) and `6m 00s` at `40 km` (`34/34` covered) vs `~35 min` constant-warp baseline.
- **Thermal loop isolation (fleet invariant):** Keep `Loop 0` (Emancipator `1,400 K`), `Loop 1` (Garnet `750 K`), and `Loop 2` (Phoebe 4 `MX-0` `750 K`) strictly separate before docking any SystemHeat craft.

## 5. FSW, Mission & Pipeline Refinements
- **`fsw/specs.py` (`ODYSSEUS_1`):** Replace `sspxTelescopeObservation` with MM-patched `infraredTelescope` (`InSpaceHigh` only).
- **`fsw/science.py` (`copies=2`):** Reset/discard leftover uncollected duplicate data on reusable sensors after dual-box collection so subsequent altitude zones (e.g. low-space CRANE) are not skipped.
- **SystemHeat Loop-ID audit + VAB fix:** Add cross-dock thermal loop collision check (`tools/inspect_craft.py` / `fsw/specs.py`) and save `VAB/Phoebe 4.craft` reactor + `4×` radiators permanently on `Loop 2`.
- **`fsw/science.py` / `fsw/phases.py` (lab cleaning):** Add lab `Clean Experiments` helper to reset single-use Goo/Materials when docked to a lab-equipped mothership.
- **`tools/status.py --containers`:** Show single-copy / unbalanced subject diffs across dual science boxes to catch missing duplicates before departing a biome.
- **`mc/server/runner.py` / `tools/lint.py`:** Enforce literal `mission.step("...")` string calls (or resolve loop step names in AST scanning) so every step appears in Mission Control's Resume dropdown.
