# Aphrodite 1 — Post-Flight Debrief

## 1. Outcome & Cost
- **Result:** All 4 mission targets succeeded on the first launch (`0` crew, 100% hull intact on orbiter & drop-probe): `Flyby Eve`, `SCAN Gilly`, `SCAN Eve`, and `Explore Eve (Probe)` Flyby + Land (`4/5`; return leg has no deadline for future Eve ascent). `1` burnout handover (`eve_polar_orbit`, `84.3 m/s` short), `1` tight-cap handover + patch (`eve_deorbit`, `max_dv_ms 300 -> 450`), `1` planned LKO wait detach (`r2`), and `1` mid-transit KSP crash recovered cleanly from `Y34 D095` autosave (`--from eve_approach`, `0` fuel lost). Scripts: `aphrodite_1.py` (`193` LOC) + `aphrodite_1_lander.py` (`44` LOC); `2,189` samples, `68` events, `15` WebP photo ops (`6` auto + `9` manual).
- **Window:** `Y33 D322 02:09` (`UT 301,392,553`) -> `Y35 D244 03:41` (`UT 318,116,479`), **`774.3` Kerbin days (`1.82` Kerbin years)** (`195.0 d` LKO wait, `159.0 d` transit, `420.3 d` Eve/Gilly ops & scans; `91m 31s` wall `14:58:08–16:29:39`).
- **Craft:** `VAB/Aphrodite 1` (`134.4 t` pad live / `134.78 t` offline, `69` parts, `7,839 m/s` pad stock Vac / `7,979 m/s` offline): `Atlas 2` (`S1+S2`) + `23.08 t` `Aphrodite 1` (`Terrier` orbiter/relay + `1.1 t` `Ant`/`HeatShield1`/`parachuteSingle` drop-probe).
- **Economy & Science:** Started `$342.4k` (`+$385.2k` advances -> `$727.6k`), rollout `-$177.7k`, ended **`$3,390,207`** (**`+$3.05M` net gain**) and **`1,243.6` sci** (incl. `Hestia 1` lab transmissions + `~259.1` sci direct probe transmissions: `~63.0` Gilly high orbit + `~196.1` Eve Lowlands surface).
- **Eve Landing:** `(-30.82°, +0.66°)` **Lowlands** (`598 m` alt, **`2.4 m/s`** touchdown, `96.7%` EC). Entry (`69.7 km` Pe, `0.7 t`): **`3,457 m/s`** peak surface (`3,459` orbital, `83.4 km`), Mach **`20.91`** (`76.7 km`), **`2,176 K`** root skin (`72.4 km`), **`7.68 g`** aero peak (`46.8 km`), **`15.01 kPa`** Max-Q (`46.1 km`), **`4.58 g`** chute peak (`877 m` radar).

## 2. Planned vs Actual Δv
| Stage / Leg | Planned / Budget | Actual Δv | Residual | Notes |
|---|---:|---:|---:|---|
| Atlas 2 S1+S2 Ascent (`100 km`) | `~3,400 m/s` (`3,836` Vac) | `~3,343 m/s` | `493 m/s` (S2) | S1 sep `18.3 km` (`20.3 kPa` Max-Q); fairing `55.5 km` (`+32 m/s`); circ `174.1 m/s` |
| Orbiter Eve Transfer & Approach | `<= 1,350 + 650` | `1,298.2 m/s` | `3,026 m/s`* | `1,014.7` TEI (`Y34 D091`, `~50 m/s` finite-burn loss) + `279.5` MCC + `4.0` SOI Pe (`300 km`) |
| Orbiter Eve Capture & Gilly Xfer | `<= 1,000 + 800` | `1,260.1 m/s` | `1,680 m/s`* | `153.1` ellipse (`30 Mm` Ap) + `746.1` `33.5°` plane match (`2.2 Mm`) + `358.5` Hohmann + `2.4` trim |
| Orbiter Gilly Capture (`88°` Polar) | `<= 900 m/s` | `24.1 m/s` | `1,654 m/s`* | `1.2` mid-course + `4.0` circ @ `23.6 km` (not `90 km`) + `18.9` inc (`10.3° -> 88.1°`) |
| Orbiter Gilly Escape & Eve Polar | `<= 120 + 2,400` | `1,359.9 m/s` | `0 m/s` (`151`* fake) | `5.5` esc + `200.4` Pe (`370 km`) + `138.6` inc (`88°`) + `1,015.4/1,099.7` circ -> `510.8×369.5 km` |
| Drop-Probe Eve Deorbit (`Ant`) | `<= 450` (was `300`) | `313.4 m/s` | `17 LF / 20 Ox` | Burned at `385 km` (`x_from_now`) -> `383.2 × 69.7 km`; jettisoned cleanly at `356.9 km` |

*\*Live fallback & offline Δv overstated Stage 3 by `~147 m/s` (real usable Terrier budget `~4,000 m/s` vs `4,144` offline / `151 m/s` phantom at burnout).*

## 3. Anomalies & Workarounds
- **Mid-transit KSP crash (`15:24:41`, `UT 309,042,106`, `Y34 D250`):** KSP crashed `27 s` before Eve SOI after the `279.5 m/s` Sun MCC. Recovered cleanly from `Y34 D095` autosave (`--from eve_approach`, `15:28:12`), `0` fuel lost (earlier `15:06:55` LKO detach/`r2` resume across the `195 d` wait also ran cleanly).
- **Gilly capture circularized at `23.6 km` instead of `90 km` (`15:41:33–15:44:06`, `UT 309,271,275`):** `phases.capture()` skipped SOI Pe trim because Gilly's `126 km` SOI put arrival alt `113.1 km <= 3 × 90 km` (`ecc < 1.0`), then circularized directly at arrival Pe (`23.6 km`). SCANsat still reached `95%+` because it scales `min_alt` down on tiny moons.
- **Stage 3 Δv overstatement & Eve circularization burnout (`16:14:02`, `UT 315,390,965`):** `inspect_craft.py` and fallback `stage_dv_ms()` counted isolated drop-probe `externalTankToroid` (`27 LF / 33 Ox`) across crossfeed-disabled `dockingPort2` and omitted `0.20 t` Ablator from `dry_mass` (`~147 m/s` phantom Δv). Combined with a `746.1 m/s` Gilly plane match at `2.2 Mm` (near Pe), `Terrier` burned out `84.3 m/s` short of `370 km` circular -> settled safely in `510.8 × 369.5 km` (`88.0°`), still completing Eve scan and probe drop.
- **Lander `eve_deorbit` tripped tight `max_dv_ms=300.0` (`16:16:30`, `UT 318,114,640`):** Non-Kerbin `phases.deorbit()` burned via `at="x_from_now"` at `392.1 km` (not `510.8 km` Ap), planning `308.0 m/s` vs the `300.0 m/s` cap. Patched `max_dv_ms=450.0` and resumed (`16:17:27`, `313.4 m/s`, `0` fuel lost).

## 4. Calibrated Constants & Follow-ups
- **Eve atmospheric entry baseline (`0.7 t`, `HeatShield1`, `parachuteSingle`, `69.7 km` Pe):** Peak `3,457 m/s` (`Mach 20.91`), `2,176 K` root skin, `7.68 g` aero / `15.01 kPa` Max-Q (`46–47 km`), semi-deploy `38.2 km` radar (`210 m/s`), full deploy `996 m` radar (`48.3 m/s`, `4.58 g`), steady sink `2.5 m/s`, `2.4 m/s` dry touchdown (`96.7%` EC). `65–70 km` Pe is flight-proven for uncrewed Eve drop-probes.
- **Eve/Gilly Stage 3 budget (`Atlas 2` + `Terrier`):** Real `~4,000 m/s` left zero circularization margin after a `746 m/s` low-altitude Gilly plane change; carry `>= 4,300 m/s` or match planes near capture Ap.
- **Action items:** Fix `phases.capture()` small-SOI target altitude raise; isolate crossfeed-disabled tanks & include `Ablator` in `dry_mass` in `inspect_craft.py` and `fsw/phases.py`; burn non-Kerbin `phases.deorbit()` at Ap when eccentric (`Ap - Pe > 20 km`).

## 5. FSW, Mission & Pipeline Refinements
- **`phases.capture()` small-SOI altitude raise (`fsw/phases.py`):** When arrival Pe misses `alt_km` on tiny-SOI bodies (`alt_now_km <= 3 × alt_km`, e.g. Gilly), raise/lower to `alt_km` instead of circularizing at arrival Pe.
- **Crossfeed-isolated Δv & Ablator dry mass (`tools/inspect_craft.py`, `fsw/phases.py`):** Stop summing fuel across `crossfeed=False` docking ports and count non-propellant resources (`Ablator`) in `dry_mass` so offline audits and fallback `stage_dv_ms()` match actual burnable Δv.
- **`max_dv_ms` sanity-cap guidance (`oops-delegation` / `Mission Author`):** Size `max_dv_ms` as a runaway-node sanity cap (`>= 1.5–2×` nominal, covering off-circular/non-apsis burns) rather than hugging nominal circular Δv.
- **Stage 3 anti-redundancy (`Mission Author` / `Pre-Flight Auditor`):** Drop redundant tight per-call caps or duplicate guards where `phases.*` defaults already protect the burn, and keep future mission scripts thin (`aphrodite_1_lander.py` at `44` LOC is a clean child-script template).
