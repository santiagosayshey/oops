# OOPS Post-Mission Report: Ares 1

**First Interplanetary Mission & Blind Duna Dust-Storm Touchdown (`Argo` Bus Maiden Flight)**
**Date:** 2026-12-13 | **Save Mode:** Hardcore (No Reverts, Ground Stations Off, Signal Required, Plasma Blackout)
**Vehicle:** `Ares 1` (Uncrewed `Argo` Sample-Return Bus on `Atlas 2 Booster`, `121.75 t` pad mass, `88` parts)

---

## Executive Summary

`Ares 1` marked the OOPS Program's first interplanetary flight and the maiden voyage of the standardized `Argo` sample-return bus, launched atop an `Atlas 2` heavy-LKO booster (`1,747 m/s` spare in `125 km` LKO). Departing right at the Kerbin–Duna transfer window (`1,033.5 m/s` ASAP ejection), `Ares 1` crossed `~35 Gm` of interplanetary space, captured cleanly into a `76.6 × 74.3 km` Low Duna Orbit (`678.3 m/s`), and collected complete High Space and Low Space Duna science suites.

During atmospheric entry into Duna's Lowlands (`Pe 15.0 km`), all four `RealChute` radial parachutes (armed above atmosphere at `58 km`) deployed into supersonic airflow at `~900 m/s` and were torn away — plunging `Ares 1` into a zero-visibility **volumetric Martian dust storm** (`StockVolumetricClouds` + `SPVE`). With no parachutes and zero visual reference to the ground, Flight Operations executed a full manual propulsive descent on `Terrier` (`1,123 m/s` remaining). Automated descent telemetry swept High Flying (`45.0 km`) and Low Flying (`10.8 km`) Duna science into `Experiment Return Unit` moments before `Terrier` ran dry meters above the surface. In a split-second emergency hot-stage, the operator jettisoned the empty `Terrier` lander stage and landed the bare **`48-7S "Spark"`** upper return stage **dead vertical (`89.7°`, `0.00 m/s`, no landing legs)** on Duna's Lowlands at `2.8 km` elevation — banking **`FlybyDuna`** and KARA **`Fly By Duna` + `Land on Duna`** (`+$1.45M` net profit).

On attempted liftoff from Duna (`1,747 m/s` on `Spark` targeting a minimal `55 km` LDO for a razor-thin return shot), a flight-software configuration bug (`launch_to_orbit(..., deploy_antennas=True)`) triggered MechJeb's `auto_deploy_antennas` to retract both `HG-55` dishes on liftoff. With `requireSignalForControl = True`, signal dropped to `0%`, freezing `Spark`'s throttle open at `100%` right past `Ap 55.3 km` and burning all `1,747 m/s` straight into a **Duna escape trajectory (`Ap -5,976 km`)**.

Yet `Ares 1` refused to go quietly. As the spent probe cleared Duna's atmosphere into deep space with `1,500/1,500 EC`, its final goodbye transmission beamed **all `25` stored Duna experiments** (`High Space`, `Low Space`, `High Flying`, `Low Flying`, and `Surface`) straight back to KSC — delivering **`+587.3` net science** (`115.1 -> 702.4` sci in bank!) and leaving `Ares 1` drifting intact in solar orbit with its `Landed on Duna` contract stamp preserved.

### Mission Outcomes

| Metric | Result |
| --- | --- |
| **Mission Classification** | **Partial Success — Interplanetary Milestone Achieved** (Flyby, Orbit, Landing & Science Transmission Complete; Return Deferred) |
| **Funds** | `$2,988,992` post-mission (**`+$1,456,493` net gain** from `$1,532,499`) |
| **Science** | `702.4` banked (**`+587.3` net sci** transmitted + contract rewards from `115.1`; `Hestia 1` lab holds `~244` more) |
| **Reputation** | `736.8` (**`+42.5`** from `694.3`) |
| **Contracts Completed** | `FlybyDuna` (`+$300k`, `+25` sci); KARA `Explore Duna (Probe)` milestones `Fly By Duna` (`+$562.5k`, `+25` sci) & `Land on Duna` (`+$718.75k`, `+31` sci) |
| **Contract Remaining** | KARA `Explore Duna (Probe)` → `Return Home` (`+$1,218,750`, `+38` sci — open for future Claw rescue of `Ares 1` or `Ares 2`) |
| **Duna Science Transmitted** | **`25` experiments** across 5 zones (High Space, Low Space, High Flying, Low Flying, Lowlands Surface) |
| **Final Vessel State** | `Ares 1` intact, escaping Duna into solar orbit (`0 m/s`, `1,500/1,500 EC`, `200/200` Ablator, `Landed on Duna` stamp intact) |
| **Bonus Career Milestone** | During `Ares 1`'s cruise, `Hestia 1` completed its **`SSOneYear`** 1-year timer while staying `100%` Snack-neutral (`2,167` Snacks + `479` Soil = `2,646` total conserved) |

---

## Vehicle Architecture

| Stage | Hardware | Specs & Role |
| --- | --- | --- |
| **LV S1 (`Stage 7`)** | `Atlas 2` (`2× Jumbo-64` `LCH4/Ox`, `Allosaur` `1,850 kN`, `4×` Clamps) | `121.75 t` pad mass, `1.48` SL TWR, `1,799 m/s` Vac |
| **LV S2 (`Stage 6`)** | `Atlas 2` (`Jumbo-64` + `X200-16` + `FL-T6000` `LCH4/Ox`, `Iguanodon` `1,000 kN`) | `1.83` Vac TWR, `3,212 m/s` Vac → **`1,747 m/s` spare in `125 km` LKO** |
| **Lander (`Stage 5`)** | `Argo` Squat `2.5 m` (`Rockomax X200-8` + `EP-25` + `Terrier`, `4× LT-2`, `4× SC-9001`, `4× Goo`, `2× Magnetometer`, `Atmo/Grav/Seis/Therm/Baro`, `4× RC.radial`) | `10.21 t`, `1,885 m/s` Vac (`2.03` Duna TWR), pure `LF/Ox` (zero boiloff) |
| **Return (`Stage 2`)** | `Argo` Upper (`FL-T200`, `EP-12` + `48-7S "Spark"`, `Z-1k`, `15 kNm` RW, `2× HG-55` `45.8 Gm`, `4× SP-W 3x2`) | `2.31 t`, `1,783 m/s` Vac (`3.00` Duna TWR) |
| **Capsule (`Stage 0–1`)** | `RC-XS1` (Root, `Probe`) + `Experiment Storage Unit` + `Heat Shield (1.25m)` + `RC.stack` (`RealChute`) | Dual science containers (`RC-XS1` + `ScienceBox`) above `HeatShield1` |

---

## Flight Chronology

### Phase 1: Launch, `ASAP` Transfer & Interplanetary Cruise (`12:03 – 12:18`)

After warping `308` Kerbin days at KSC into the Kerbin–Duna transfer window (`UT = 102,971,826 s`), `Ares 1` lifted off cleanly at `12:04:03` atop `Atlas 2`, dropped its fairing at `55.2 km`, and circularized into a dead-flat **`125.3 × 125.3 km` (`0.1°`)** parking orbit with **`1,747 m/s`** still in Stage 2 (`5,429 m/s` total).

![Ares 1 in 125 km Low Kerbin Orbit atop Atlas 2 Stage 2](images/ares_1/01_lko_orbit.webp)
*`Ares 1` parked in `125.3 × 125.3 km` LKO atop `Atlas 2` Stage 2 prior to trans-Duna injection.*

Because MechJeb's circular phase-angle solver jumped `900.5` days to the next synodic cycle (`~8.8` days past circular peak), `_plan_and_confirm_transfer` automatically selected the immediate **`ASAP` window: `1,033.5 m/s` in `27` minutes** (only `26.5 m/s` above absolute minimum). `Atlas 2` Stage 2 executed the ejection burn cleanly (`713 m/s` remaining), warped into Sun SOI, fired a `150.4 m/s` course correction toward Duna, and separated cleanly at `12:15:41`. A tiny **`0.3 m/s` trim** on `Terrier` locked Duna periapsis dead-on at **`75.5 km`**.

### Phase 2: Duna Arrival & Low Duna Orbit (`12:18 – 12:23`)

`Ares 1` crossed into Duna SOI at `12:18:49` (`47,602 km` alt, `Pe 75.5 km`, `Sig 52%`), instantly clearing **`FlybyDuna`** and **`Fly By Duna`** and sweeping **`7` High Space experiments** (`Materials Study`, `Mystery Goo`, `Magnetometer`, `Gravioli`, `Barometer`, `Thermometer`, `Telemetry` — `~192` base sci) into `Experiment Return Unit`.

![Ares 1 entering Duna SOI in High Space](images/ares_1/01_duna_high_space.webp)
*First OOPS arrival at Duna (`47,602 km`, High Space science collected).*

At `12:21:13`, `Terrier` executed a **`678.3 m/s` orbital capture burn** at periapsis (`Rockomax X200-8` draining cleanly through `EP-25`), inserting into a textbook **`76.6 × 74.3 km` (`0.3°`) Low Duna Orbit** with **`1,161 m/s`** remaining in `Terrier` (`3,002 m/s` total). Seven Low Space experiments (`14` total stored) and an orbital photo op were captured immediately.

![Ares 1 in 75 km Low Duna Orbit](images/ares_1/02_duna_low_orbit.webp)
*`Ares 1` orbiting Duna at `75.6 km` following the `678.3 m/s` capture burn.*

---

### Phase 3: The Blind Martian Dust-Storm Descent & Bare-Nozzle Save (`12:26 – 12:37`)

At `12:26:39`, `Ares 1` fired a **`37.6 m/s` deorbit burn** (`Pe 15.0 km`) roughly `150°` west of the sunlit Kerbin-facing Lowlands, warped to `58 km`, locked SAS Retrograde, extended `4× LT-2` legs, and staged its `4× RC.radial` Duna chutes (keeping Stage 0 `RC.stack` safely packed).

* **45.0 km (High Flying):** Automated descent telemetry swept `4` High Flying experiments (`Atmosphere Analysis`, `Barometer`, `Thermometer`, `Telemetry` → `18` experiments stored).
* **30 km → 25 km (Chute Loss at `900 m/s`):** Because `RealChute` had been armed at `58 km` with `minDeployment = 30 km` (drogues) and `25 km` (mains), both chute pairs deployed straight into **`~900 m/s` Mach 3+ airflow** and were immediately destroyed.
* **Blind Dust-Storm Descent (`25 km → 0 m`):** Dropping through a thick, opaque **volumetric Duna dust storm** (`StockVolumetricClouds` + `SPVE`) with zero visual reference to the terrain below, the operator dropped warp to `1×`, held Surface Retrograde on instruments, and committed `Terrier` (`1,123 m/s` remaining) to a full propulsive emergency landing.
* **10.8 km (Low Flying Science Mid-Emergency):** Even as `Ares 1` fought gravity and supersonic drag through the blinding storm, the mission script automatically triggered Low Flying science at `10.8 km` (`12:35:41`), sweeping **`6` Low Flying experiments** — including `Materials Study`, `Mystery Goo`, and `Atmosphere Analysis` — into `Experiment Return Unit` (`24` experiments secured!) and snapping a dramatic mid-storm frame:

![Ares 1 descending blindly through a Duna dust storm at 10.8 km](images/ares_1/01_duna_chutes_descent.webp)
*`Ares 1` fighting through the opaque Duna dust storm at `10.8 km` after losing all four radial parachutes.*

* **Touchdown (`12:37:03` — Split-Second Hot-Stage Save):** Fighting gravity losses during a high-altitude propulsive descent exhausted `Terrier` literally **meters above Duna's Lowlands**. With zero ground visibility and `Terrier` flaming out, the operator hit Stage 2 at the last millisecond — firing `EP-12` to ditch the empty `2.5 m` lander stage, lighting the **`48-7S "Spark"`** upper stage for a desperate `~30 m/s` final arrest, and setting the bare **`Spark` engine bell** down onto Duna at **`2.8 km` elevation** with **`0.00 m/s` velocity and `89.7°` dead-vertical pitch** — zero landing legs, zero damage, and **`1,747 m/s` still in the tank**.

![Ares 1 standing dead-upright on Duna Lowlands on its bare Spark nozzle](images/ares_1/02_duna_surface.webp)
*Against all odds: `Ares 1`'s bare upper return stage standing dead vertical (`89.7°`) in the Duna dust fog on its `Spark` nozzle, solar panels extended and `25` experiments secured.*

Automated surface ops extended all four `SP-W 3x2` solar panels, recorded Duna Lowlands Surface Telemetry (`25` experiments stored!), and cleared KARA **`Land on Duna`** (`+$718.75k`, `+31` sci).

---

### Phase 4: Duna Liftoff Anomaly & `Ares 1`'s Final Parting Gift (`12:48 – 12:55`)

With `1,747 m/s` left on `Spark` at `2.8 km` elevation, orbital analysis showed an aggressive **`55 km` LDO** climb (`~1,120–1,200 m/s`) would leave `~545–625 m/s` — right on the razor's edge of a direct Duna → Kerbin return (`~580–630 m/s`) or safe `55 km` orbital park for a future Claw retrieval.

At `12:48:33`, `Ares 1` lifted off cleanly from Duna's Lowlands on a textbook gravity turn (`Inc 0.3°`). However, `missions/ares_1.py` had passed `deploy_antennas=True` to `craft.launch_to_orbit(...)`, which enabled MechJeb's `settings.auto_deploy_antennas = True`. On liftoff, MechJeb **automatically retracted both `HG-55` dishes** to protect them in atmosphere. Under Hardcore `requireSignalForControl = True` at `~20 Gm` from Kerbin, signal immediately dropped to **`0%`**, locking `Spark`'s throttle **stuck at `100%`**. When MechJeb reached `Ap 55.3 km` (`12:50:07`, `Coasting to edge of atmosphere`), it could not cut throttle — burning all `1,747 m/s` through `Ap 6,192 km` straight onto a **Duna escape trajectory (`Ap -5,976 km`)** before running dry at `50.2 km`.

**The Final Present from `Ares 1`:**
As the dry probe coasted cleanly out of Duna's atmosphere into interplanetary space (`1,500/1,500 EC` intact), `Ares 1` regained antenna deployment and beamed **all `25` stored Duna experiments** — High Space, Low Space, High Flying, Low Flying (`Materials Study` + `Mystery Goo` + `Atmosphere Analysis`), and Lowlands Surface — straight home to KSC as its farewell transmission, boosting the program's science bank to **`702.4`** (**`+587.3` net science!**) alongside **`+$1.46M`** in contract earnings.

---

## Engineering Post-Mortem & Fixes Applied

| # | Incident | Root Cause | Permanent Fix Applied |
|---|---|---|---|
| **1** | All `4× RC.radial` Duna chutes destroyed at `30/25 km` | Chutes were armed at `58 km` while `Ares 1` was still supersonic (`~900 m/s`), triggering `RealChute`'s `minDeployment = 30/25 km` into Mach 3+ airflow. | Logged in [ksp-reference/SKILL.md](file:///home/schau/code/ksp/.agents/skills/ksp-reference/SKILL.md#L49): **never arm Duna chutes above `~400 m/s`** (retro-brake with engine first or wait below Mach 1.3 before staging chutes). |
| **2** | Throttle frozen at `100%` during Duna liftoff → unintended Duna escape | `launch_to_orbit(..., deploy_antennas=True)` enabled MechJeb `auto_deploy_antennas = True`, which actively retracts deployable antennas on liftoff. On Duna (unlike Kerbin, where KSC reaches internal `5k`), this caused `0%` CommNet under `requireSignalForControl = True`. | Fixed in [fsw/ascent.py](file:///home/schau/code/ksp/fsw/ascent.py#L158-L163): `settings.auto_deploy_antennas` is now enabled **only when `body.name == "Kerbin"` or `vessel.crew_count > 0`**, preventing MechJeb from ever retracting an uncrewed off-Kerbin probe's dishes on liftoff. |
| **3** | `OperationInterplanetaryTransfer` jumped `900.5` days in LKO | `wait_for_phase_angle=True` saw Kerbin `~8.8` days past circular Hohmann peak and jumped a full 2.1-year synodic cycle. | `_plan_and_confirm_transfer` now automatically tests `wait_for_phase_angle=False` (`ASAP`) whenever wait exceeds `30` days and previews `dV` + `T-N days` for operator sign-off. |
| **4** | Atmospheric descent science initially left manual | Optional flying science wasn't codified upfront during mission design. | Automated High Flying (`12.5–45 km`) and Low Flying (`< 11 km`) science sweeps in [missions/archive/ares_1.py](file:///home/schau/code/ksp/missions/archive/ares_1.py) (which ran mid-emergency and saved `10` flying experiments!), and codified upfront optional-science planning in `ksp-reference`. |

---

## What's Next for Duna
* `Ares 1` remains **intact in solar orbit** near Duna with `200/200` Ablator, `RC.stack` packed, and its `Landed on Duna` stamp permanently recorded — keeping the door open for a future nuclear `AGU Jr.` Claw recovery if OOPS ever chooses to bring its first interplanetary pioneer home for the museum (and `+$1.22M`).
* Alternatively, **`Ares 2`** (same proven `Argo` bus on `Atlas 2`, now protected by both FSW & chute-timing fixes!) can fly a clean round-trip sample return on the next Duna window to close out KARA `Explore Duna (Probe)`.
