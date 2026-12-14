# OOPS Post-Mission Report: Orion 1

**Apollo 10-Style Crewed Minmus Polar Orbit, Uncrewed Phoebe 1 LOR Dress Rehearsal & Propulsive Hestia 1 Lab Supply**
**Date:** 2026-12-14 | **Save Mode:** Hardcore (No Reverts, Ground Stations Off, Signal Required, Plasma Blackout)
**Vehicle:** `Orion 1` (`Kronos 1` + `Athena 2` CSM + `Phoebe 1` 2-Stage Lander, `125` parts, `272.35 t` wet, `$199,732`) | **Crew:** OG 4 (`Jebediah`, `Valentina`, `Bill`, `Bob` in `Athena 2`; `0` crew in `Phoebe 1`)

---

## Executive Summary

`Orion 1` inaugurated the OOPS Apollo-style `Orion` Minmus program on Hardcore (`No Reverts`) with a complete end-to-end qualification of the `Kronos 1` heavy lifter, `Athena 2` Command/Service Module, and reusable 2-stage `Phoebe 1` Minmus lander. Following an Apollo 10 profile, the OG 4 crew flew `Athena 2` into an `85.0°` polar Minmus orbit, swept Space Low (`25 km`) and Space High (`45 km`) for dual-copy orbital science, and released `Phoebe 1` uncrewed under `OKTO2` avionics to prove autonomous landing, surface science collection, `EP-18` / `Spark` ascent staging, and Lunar Orbit Rendezvous (LOR) redocking before any crew steps onto the lander on `Orion 2`.

Every phase executed cleanly with zero debris left in Minmus or Kerbin orbit:
- **`Kronos 1` S-IVB TMI & Impact (`11:38 – 11:56`):** Delivered the full `33.3 t` `Athena 2` + `Phoebe 1` stack to a `100.2 × 100.1 km` LKO parking orbit with `1,424 m/s` remaining on Stage 2 (`MU-4U 'Vulture'`), performed the `6.06°` plane match (`237.4 m/s`) and `907.0 m/s` Trans-Minmus Injection (`279 m/s` still unused), supported nose-to-nose Transposition & Docking, and disposed of Stage 2 cleanly onto a **`Pe = -51.0 km`** Minmus impact trajectory.
- **Uncrewed `Phoebe 1` LOR Dress Rehearsal (`12:35 – 12:51`):** Touched down autonomously on sunlit `Great Flats` at **`-0.1 m/s` vertical speed** (`pitch 90.0°`), collected dual-copy surface science across 6 instruments into twin Ascent Stage `Experiment Storage Units`, staged cleanly off the Descent Stage via `EP-18 Engine Plate`, launched on the `48-7S "Spark"` (`1,114 m/s` at liftoff; `874 m/s` remaining in orbit), closed from `74.2 km` to `49.7 m` (`0.08 m/s`), hard-docked with `Athena 2` at `0.35 m/s`, transferred all surface samples into `Athena 2`, and deorbited its spent Ascent Stage onto a **`Pe = -5.0 km`** Minmus impact.
- **Propulsive `Hestia 1` Lab Supply & Recovery (`12:52 – 13:14`):** `Athena 2` waited `24 h` for an aligned `203.0 m/s` polar Trans-Earth Injection, captured propulsively at Kerbin (`136.5 m/s` apoapsis capture + `92.3 m/s` equatorial plane change + `759.4 m/s` LKO capture), rendezvoused to a `30 m` standoff off `Hestia 1` for EVA delivery of duplicate `ScienceBox #2` into the `PMA-4 'Nature'` lab (`48.7 -> 554.1` Data, `~2,770` sci cooking), deorbited (`88.3 m/s`, `369 m/s` spare still onboard before SM sep), and landed safely on a Kerbin mountainside (`2.19 km` MSL) under `RealChute` at `6 m/s`.

### Mission Outcomes

| Metric | Result |
| --- | --- |
| **Mission Classification** | **Full Success** (Crewed Minmus polar orbit + uncrewed `Phoebe 1` LOR qualification + propulsive `Hestia 1` lab resupply + zero orbital debris) |
| **Crew** | OG 4 (`Jeb`, `Val`, `Bill`, `Bob`) aboard `Athena 2`; all 4 recovered intact on Kerbin (`2.19 km` MSL mountainside touchdown) |
| **Contracts Closed** | **`First Crewed Orbit of Minmus`** (`+$180k` total, `+15` sci) + Minmus crewed orbit/flyby World Firsts; advanced KARA `Explore Minmus (Crew)` (`Fly By Minmus` verified; crewed landing queued for `Orion 2`) |
| **Funds** | **`$3,139,505`** post-recovery (**`+$1,055,696` net gain** from pre-mission `$2,083,809`, after `$199,732` launch cost) |
| **Science Pipeline** | **`1,234.4` banked** (`+412.0` immediate recovery from `822.4`) + **`Hestia 1` `PMA-4 'Nature'` lab `554.1` Data (`~2,770` sci cooking) + `99.0` stored** = **`~4,103.4` total science pipeline** (over `2×` the `1,850` sci required for `R.A.P.I.E.R.`/`S.C.I.M.I.T.A.R.` + `Mk3` + `Big-S`) |
| **Reputation** | **`766.7`** (`+29.7` from `737.0`) |
| **Hardware Proven** | `Kronos 1` (`4,936 m/s` vac LKO+TMI + `Pe -51.0 km` impact), `Athena 2` CSM (`369 m/s` spare after propulsive `Hestia 1` stop), `Phoebe 1` 2-stage lander (`2,339 m/s` design / `2,460 m/s` KER flown, `90.0°` touchdown, clean `EP-18` ascent & LOR dock, `Pe -5.0 km` impact) |
| **Flight Telemetry Archive** | Craft Studio V4 rocket ascent recording saved (`logs/flights/Orion_1_20261214_113830.jsonl`, `189` samples, `5` events) |

---

## Pre-Flight Engineering & Pad Verification

Three engineering checks completed prior to rollout eliminated high-risk failure modes before committing `Orion 1` to Hardcore:

1. **Blueprint-to-VAB Lander Development (`docs/blueprints/phoebe_1.json` -> `VAB/Phoebe 1`):**
   - `Phoebe 1` was drafted in 2D/3D CAD to fit strictly inside `Kronos 1`'s `3.75m AE-FF3` interstage (`3.30 m` stowed leg diameter, `1.23 m` axial clearance beneath `Athena 2`'s `Poodle`) while providing a `5.88 m` deployed `LT-2` stance with `+0.77 m` `Terrier` nozzle clearance over Parallax boulders.
   - During VAB integration, the Ascent Stage was upgraded to a `1.875m` `FL-TX220 Fuel Tank` + `EP-18 Engine Plate` carrying twin `Experiment Storage Units` (dual-copy recovery + lab feed), `4× SP-L 1x6` shrouded solar arrays, `70 MP` RCS tankage (`Mk2 Lander Can` + `4× Stratus-V Minified`), and `4× SC-9001R` + `4× Mystery Goo` on the lander stack (`9.60 t` wet on pad, `$44,248` standalone).
2. **Zero-Cost Launchpad Separation Test (`$0` net):**
   - Before stacking `Phoebe 1` onto `Kronos 1`, an on-pad dry separation and crew-ladder clearance test caught a real inter-vessel part collision between `SC-9001R` radial bays and the `EP-18` / `FL-TX220` Ascent waist. Repositioning the radial bays and verifying clean upward separation on the pad prevented a fatal Minmus surface staging jam on Hardcore.
3. **Single-Vessel Multi-Script Architecture & Focus Guards:**
   - Flight software was split cleanly into three single-vessel scripts (`orion_1.py`, `orion_1_s2_disposal.py`, `orion_1_phoebe.py`) with `craft.require_vessel(...)` part checks at every resume boundary. That guard paid off in Minmus orbit at `12:35:35`, halting immediately when focus was still on `Orion 1 Lander` instead of `Athena 2`.

---

## Vehicle Architecture (`VAB/Orion 1.craft` — 125 Parts, `272.35 t` Wet)

| Stage / Module | Key Parts | Mass / Propellant & Performance |
| --- | --- | --- |
| **Kronos 1 Stage 1 (Core, Stg 8)** | `2× Kerbodyne S3-14400`, `1× KS-600AJ 'Manatee'` (`4,500 kN` vac / `4,076 kN` pad), `4× TT18-A` clamps | `272.35 t` stack wet (`144.0 t` LF/Ox), `1.52` SL TWR, `2,324 m/s` vac Δv (`99 s` burn) |
| **Kronos 1 Stage 2 (S-IVB, Stg 7)** | `S3-7200` + `S3-3600` + `FL-T9000 Service Tank`, `MU-4U 'Vulture'` (`1,000 kN`, `386 s` vac), `OKTO2`, `2× SP-L 1x6`, `2× Communotron 16-S`, `240 MP` + `8× RV-105x5`, `3.75m AE-FF3` interstage fairing | `96.05 t` wet (`LqdMethane/Ox`), `1.06` Vac TWR, `2,612 m/s` vac Δv (`4,936 m/s` LV total; `1,424 m/s` spare in LKO, `279 m/s` spare post-TMI) |
| **`Phoebe 1` Descent Stage (Stg 5/4)** | `EP-25` adapter, `Rockomax X200-8` (`288 LF / 352 Ox`), `LV-909 "Terrier"` (`60 kN`, `345 s` vac), `4× LT-2` struts, `4× SC-9001R`, `GRAVMAX`, `2HOT`, `Double-C Seismic`, `PresMat`, `Conformal Storage Unit`, twin ladders | `9.60 t` combined lander wet, `1,346 m/s` KER vac Δv at Minmus undock (`~17` Minmus TWR) |
| **`Phoebe 1` Ascent Stage (Stg 2)** | `Clamp-O-Tron`, `OKTO2`, `Small Inline RW` (`20 kNm` total), `Mk2 Lander Can` (`0` crew on `Orion 1`), `4× SP-L 1x6`, `2× Z-400` (`1,550 EC`), `2× ScienceBox`, `Communotron DTS-M1`, `70 MP` + `4× RV-105x5`, `FL-TX220` (`99 LF / 121 Ox`), `4× Mystery Goo`, `EP-18`, `48-7S "Spark"` (`20 kN`, `320 s` vac) | `3.75 t` wet (`1.10 t` LF/Ox), `1,114 m/s` KER vac Δv at Minmus liftoff (`874 m/s` rem after circularization) |
| **`Athena 2` Service Module (Stg 6/3)** | `TD-25 Decoupler`, `FL-T6000 Service Tank` + `Rockomax X200-16` (`1,080 LF / 1,320 Ox`), `RE-L10 "Poodle"` (`250 kN`), `2× SP-10L`, `4× Z-800` (`4,250 EC` CSM total), `170 MP` + `4× RV-105x5`, `2× Magnetometer`, `GRAVMAX`, `2HOT`, `Double-C`, `PresMat`, `2× Mystery Goo` | `23.72 t` CSM wet solo (`2,421 m/s` vac Δv solo; `1,244 m/s` rem after polar Minmus capture with `Phoebe 1`; `888 m/s` rem in LKO; `369 m/s` spare post-deorbit) |
| **`Athena 2` Command Module (Stg 1/0)** | `Launch Escape System` (jettisoned `60.1 km`), `Clamp-O-Tron`, `RealChute Stack Chute` (`RC.stack`), `Communotron DTS-M1`, `2× ScienceBox` (above heat shield), `Mk3B 'Pandora'` pod (Root, OG 4 crew), `4× Radial Snack Tin` (`800` Snacks), `OKTO2`, `2.5m Heat Shield` (`800` Ablator) | Reentry-protected crew cabin + dual science vaults (`ScienceBox #1` Kerbin recovery, `ScienceBox #2` `Hestia 1` lab) |

---

## Flight Chronology (`2026-12-14`, `11:38 – 13:14`)

### Phase 1: `Kronos 1` Launch, LKO Insertion & Trans-Minmus Injection (`11:38 – 11:48`)
- **`11:38:18 – 11:38:30` (`launch_lko`):** Root control verified on `Mk3B 'Pandora'` with OG 4 crew (`Jeb`, `Bill`, `Bob`, `Val`). `KS-600AJ 'Manatee'` ramped cleanly over `1.4 s` under clamps to `4,076 kN`, releasing at T-0 (`11:38:29`). The Craft Studio V4 rocket recorder started at liftoff (`Orion_1_20261214_113830.jsonl`, `189` samples, `5` events).
- **`11:38:48 – 11:41:47`:** Gravity turn started at `1.0 km`. Stage 1 burned out cleanly at `30.7 km` (`Ap 61.5 km`, `11:40:18`), lighting the `MU-4U 'Vulture'` (`1,000 kN`) on Stage 7. The `3.75m AE-FF3` fairing jettisoned at `55.2 km` (`11:41:09`), followed by the suborbital `LES` jettison at `60.1 km` (`11:41:28`) and SECO at `63.1 km` (`Ap 100.0 km`, `Pe 21.2 km`).
- **`11:43:27 – 11:43:43`:** Circularized at apoapsis (`67.9 m/s`) into **`100.2 × 100.1 km`, `0.1°`** with **`1,424 m/s` remaining on `Kronos 1` S2**. Deployed `Athena 2` and `Kronos 1` S2 solar arrays and antennas while keeping `Phoebe 1` stowed inside the interstage truss.

![Orion 1 stacked in 100 km low Kerbin orbit on Kronos 1 Stage 2](images/orion_1/01_orion_1_lko.webp)
*`Orion 1` (`Athena 2` + stowed `Phoebe 1` + `Kronos 1` S2) in `100.2 × 100.1 km` LKO with `1,424 m/s` spare ahead of plane match and TMI.*

- **`11:45:28 – 11:48:44` (`tmi_burn`):** `Kronos 1` S2 matched Minmus's orbital plane (`6.06° -> 0.0°`, `237.4 m/s`) and executed a `907.0 m/s` Trans-Minmus Injection (`46.47 Mm × 100.1 km`, `6.1°`, predicted Minmus `Pe = -18.0 km`), finishing TMI with **`279 m/s` still in the tank**.

---

### Phase 2: Apollo Transposition & Docking + S-IVB Impact Disposal (`11:48 – 11:59`)
- **`11:48:45 – 11:56:20` (`transposition_and_dock`):** Outbound on the Minmus transfer trajectory, the operator separated `Athena 2` at Stage 6 (`TD-25`), backed out `~20 m`, pitched `180°`, docked nose-to-nose onto `Phoebe 1`'s `Clamp-O-Tron`, released `Phoebe 1`'s bottom `EP-25` (Stage 5), and extracted the lander cleanly from `Kronos 1` S2.
- **`11:56:20 – 11:56:21` (`orion_1_s2_disposal.py`):** Switched focus to `Kronos 1` S2 (`Orion 1 Probe`, `725 km` alt, `900/900 EC`, `238/240 MP`) and switched control to its `OKTO2`. The separation impulse had already placed Stage 2 on a direct **`Minmus Pe = -51.0 km`** impact trajectory (`SOI in 51.6 h`), confirming zero-debris Apollo S-IVB disposal with no additional burn required.

---

### Phase 3: Mid-Course Trim, `85.0°` Polar Capture & Dual-Copy Orbital Sweeps (`11:59 – 12:35`)
- **`11:59:43 – 12:01:47` (`minmus_capture_polar`):** Armed `Athena 2`'s `RE-L10 "Poodle"`, corrected predicted Minmus `Pe` from `644.8 km` to `25.5 km` with a `2.5 m/s` mid-course trim at `6.43 Mm`, and coasted `~49.9 h` into Minmus SOI (`12:01:47`).
- **`12:02:44 – 12:04:12`:** Captured into `25.5 × 25.4 km` (`158.4 m/s`) and cranked inclination from `6.0°` to **`85.0°` polar** (`182.8 m/s`) -> `25.5 × 25.5 km`, **`1,244 m/s` remaining on `Athena 2` CSM** with `Phoebe 1` still docked on the nose.
- **`12:04:12 – 12:19:57` (`minmus_low_science`):** Swept `12` polar orbits at `25.5 km` Space Low, recording dual copies (`10` unique experiments ×2 across `Crew Reports` and `GRAVMAX` scans over `Midlands`, `Lowlands`, `Poles`, `Great Flats`, `Highlands`, `Lesser Flats`, and `Greater Flats`) split between `ScienceBox #1` (Kerbin recovery) and `ScienceBox #2` (`Hestia 1` lab).
- **`12:20:46 – 12:32:56` (`minmus_high_science`):** Raised orbit to `45.0 × 45.0 km` (`7.2 + 6.8 m/s`) and swept `12` polar orbits at Space High (`5` unique experiments ×2, including Space High `Crew Report`, `GRAVMAX` over `Flats` and `Great Flats`, and `Magnetometer Report` `~35.0 sci` once unshielded).
- **`12:33:42 – 12:34:52`:** Lowered back to `25.0 × 25.0 km` (`7.0 + 7.4 m/s`) for `Phoebe 1` release. At `12:35:35`, `craft.require_vessel` caught focus still resting on `Orion 1 Lander` and cleanly aborted `orion_1.py` before handing off to `orion_1_phoebe.py`.

![Orion 1 docked with Phoebe 1 in 25 km polar Minmus orbit](images/orion_1/02_orion_1_minmus_polar.webp)
*`Athena 2` and `Phoebe 1` mated nose-to-nose in `25.0 × 25.0 km`, `85.0°` polar Minmus orbit immediately prior to uncrewed lander undocking.*

---

### Phase 4: Uncrewed `Phoebe 1` Autonomous Landing, Ascent & LOR Dock (`12:35 – 12:51`)
- **`12:35:43 – 12:35:49` (`prepare_descent` / `land_minmus`):** `Orion 1 Lander` (`Phoebe 1`, `25.0 × 23.9 km`, `1,545/1,550 EC`, `69/70 MP`) deployed `4× SP-L 1x6` arrays and `DTS-M1`, armed its `LV-909 "Terrier"` (`1,346 m/s` KER vac Δv), and selected sunlit **`Great Flats`** (`lat +0.00°, lon -98.49°, slope 0.0°`).
- **`12:36:11 – 12:40:45`:** Executed high deorbit burn (`144.4 -> 114.0 m/s`), `4.1 m/s` course correction (`0.095 m/s` residual), and braking burn from `3,437 m` radar (`162.0 m/s` Hspd). Killed horizontal velocity at `200 m` radar (`12:39:21 – 12:39:38`) and descended vertically at `-0.5 m/s` to **touchdown at `12:40:41` (`lat +0.01°, lon -98.49°, alt 3 m`, `-0.1 m/s` VS)**, settling completely level (**`0.00 m/s`, `pitch 90.0°`**).

![Phoebe 1 landed upright on Minmus Great Flats](images/orion_1/03_phoebe_1_minmus_landed.webp)
*Uncrewed `Phoebe 1` settled dead upright (`pitch 90.0°`, `-0.1 m/s` touchdown) on sunlit `Great Flats` after autonomous `Terrier` descent.*

- **`12:40:45 – 12:40:58` (`surface_science`):** Collected dual copies of all 6 surface instruments (`SC-9001R Materials Study`, `Mystery Goo` `~42.0 sci`, `GRAVMAX`, `2HOT Thermometer`, `Double-C Seismic`, `PresMat Barometer`) into `Phoebe 1`'s twin Ascent Stage `Experiment Storage Units`.
- **`12:40:58 – 12:42:20` (`ascent_liftoff`):** Computed `005.0°` northbound heading to match `Athena 2`'s `85.0°` polar plane, fired the `EP-18 Engine Plate` to leave the Descent Stage monument on `Great Flats`, armed the `48-7S "Spark"` (`1,114 m/s` KER vac Δv), and lifted off at `12:40:59`. MECO occurred at `12:41:31` (`1.9 km`, `Ap 25.2 km`, `Inc 79.6°`), followed by a `75.0 m/s` circularization burn (`12:41:59 – 12:42:20`) into `25.3 × 25.2 km` with **`874 m/s` remaining**.
- **`12:42:20 – 12:48:56` (`lor_dock`):** Starting `74.2 km` from `Athena 2`, MechJeb Rendezvous Autopilot corrected the `5.4°` plane offset (`Inc -> 85.0°`) and executed a `15.98`-orbit phasing intercept. Because both craft sat at `25 km`, MechJeb dropped `Phoebe 1`'s phasing periapsis to **`4.3 km`** (below Minmus's `5.7 km` peak elevations, though clear along this ground track), closing cleanly to **`49.7 m`, `RelV 0.08 m/s`** at `12:47:12`. MechJeb Docking Autopilot (`0.35 m/s` limit) drove straight onto `Athena 2`'s nose port, confirming **hard dock at `12:48:56`** (`MP 67/70`).

![Phoebe 1 Ascent Stage hard-docked to Athena 2 in Minmus orbit](images/orion_1/04_phoebe_1_minmus_lor_dock.webp)
*`Phoebe 1` Ascent Stage hard-docked nose-to-nose with `Athena 2` in `25 km` polar Minmus orbit following autonomous LOR rendezvous.*

- **`12:48:58 – 12:51:35` (`impact_disposal`):** Operator transferred both copies of `Great Flats` surface science into `Athena 2`'s twin `ScienceBox` units above `HeatShield2`, undocked `Phoebe 1` Ascent Stage, backed clear on RCS, and burned `17.3 m/s` retrograde (`12:51:24 – 12:51:35`) onto a clean **`Pe = -5.0 km`** Minmus impact.

---

### Phase 5: Polar TEI, Propulsive `Hestia 1` Lab Supply & Reentry (`12:52 – 13:14`)
- **`12:52:37 – 12:55:04` (`return_to_hestia`):** Resumed on solo `Athena 2` (`4,250/4,250 EC`, `144/170 MP`). Stepped `+12 h` twice until Minmus's orbital motion aligned `Athena 2`'s `85°` polar plane with the escape vector (`260.5 -> 231.0 -> 203.0 m/s`), then executed the **`203.0 m/s`** TEI burn (`12:54:10 – 12:54:33`). Entered Kerbin SOI at `12:55:04` (`51.19 Mm × 119.9 km`, `3.6°`).
- **`12:56:01 – 12:58:48`:** Executed a three-burn propulsive Kerbin capture to keep the plane change cheap:
  1. `136.5 m/s` at `Pe` -> `6.00 Mm × 119.9 km`, `3.6°`.
  2. `92.3 m/s` at `eq_highest_ad` (`845 km` alt) -> `0.0°` equatorial.
  3. `759.4 m/s` at `Pe` -> **`120.5 × 119.3 km`, `0.0°`**, **`888 m/s` remaining on `Athena 2`**.
- **`12:58:48 – 13:06:53`:** Rendezvoused with `Hestia 1` (`151.1 × 145.5 km`, `0.1°`) from `281.9 km` down to `24.5 m`, `0.0 m/s` RelV. At `~30 m` standoff, the operator paused automation for an un-docked EVA transfer of duplicate `ScienceBox #2` experiments into `Hestia 1`'s `PMA-4 'Nature'` lab (`48.7 -> 554.1` Data, `~2,770` sci cooking + `99.0` stored), preserving `Orion 1`'s standalone vessel status.
- **`13:09:42 – 13:14:21` (`reentry_and_splashdown`):** Executed an **`88.3 m/s`** deorbit burn (`151.4 × 36.0 km`; **`369 m/s` spare** still in the Service Module), warped `5.6 min` to `120 km`, stowed solar/antennas/bay, locked stock SAS Retrograde, and decoupled the Service Module (`TD-25`) at `120.5 km` (`13:10:36`). Peaked at `2,174 m/s` (`55.8 km`), armed `RC.stack` at **`15.0 km` (`330 m/s`)**, deployed full main canopy at **`832 m` radar (`89 m/s` -> `6.2 m/s`)**, and touched down safely on a Kerbin mountainside at **`2.19 km` MSL (`13:14:21`)** with all 4 Kerbals and `ScienceBox #1` intact (`+412.0` immediate science recovery).

![Orion 1 Command Module after mountainside touchdown on Kerbin](images/orion_1/05_orion_1_splashdown.webp)
*`Athena 2` Command Module resting upright at `2.19 km` MSL on Kerbin after `RC.stack` descent, delivering the OG 4 crew and `ScienceBox #1` safely home.*

---

## Lessons Learned for `Orion 2` & Future LOR Missions

1. **Always Run a `$0` Launchpad Separation Test on New Multi-Stage Landers:** Testing `Phoebe 1` on the pad before stacking onto `Kronos 1` exposed the `SC-9001R` radial collision against the `EP-18` / `FL-TX220` Ascent waist at zero career cost. Keep a mandatory pad-sep + crew-ladder check for every new lander or payload adapter.
2. **Enforce an Asymmetric Rendezvous Phasing Floor on Airless Moons:** Docking from a shared `25 km` orbit caused MechJeb Rendezvous Autopilot to dip `Phoebe 1`'s phasing periapsis to **`4.3 km`**, below Minmus's `5.7 km` highland peaks. On `Orion 2`, park `Athena` at **`45 km`** and launch `Phoebe` into **`20 km`** so phasing orbits only burn *upward* from `20 km` toward `45 km` with wide terrain clearance.
3. **Eliminate Altitude Yo-Yos in Polar Science Sweeps:** `Orion 1` captured at `25 km`, climbed to `45 km` for Space High, and dropped back to `25 km` for undocking. On `Orion 2`, run **Space Low (`25 km`) -> Space High (`45 km`, remaining at `45 km` as the LOR park orbit)** — or **Space High (`45 km`) -> Space Low (`25 km`)** if skipping `45 km` park — saving two redundant Hohmann burns and ~30 minutes of warp.
4. **Wait on the Surface for a Zero-Plane-Change Launch Window:** Launching `Phoebe 1` immediately from `Great Flats` left a `5.4°` plane offset relative to `Athena 2`'s `85°` polar orbit. On `Orion 2`, rails-warp on the surface (`<= 5.6 h` on Minmus, half a rotation) until the landing site passes directly underneath `Athena`'s orbital plane (`|r_hat · h_hat| < sin(1.5°)`), cutting LOR plane-match Δv to near zero.
5. **Use a `100 m` Standoff for Un-Docked `Hestia 1` EVA Handovers:** Station-keeping at `30 m` off `Hestia 1` leaves little visual margin around the station's solar trusses during manual EVA transfers. Set un-docked EVA rendezvous standoffs to **`100 m`**, and use full autonomous hard-docking whenever no `NewVessel`-sensitive contract flags are active.
6. **Hardware Refinements for `Phoebe 2` & `Athena 3`:**
   - Add an always-on **`Communotron 16-S`** omni antenna to `Phoebe`'s Ascent Stage so telemetry and backup probe control stay active while the `DTS-M1` dish is stowed during transposition and fairing ascent.
   - Mount `Athena`'s **`Magnetometer`** externally outside the `FL-T6000` service bay envelope so high-orbit sweeps never trigger shielded/no-data warnings.
