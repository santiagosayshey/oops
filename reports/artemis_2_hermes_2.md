# OOPS Post-Mission Report: Artemis 2 & Hermes 2

**First Crewed Mun Landing & Mun Lowlands Rescue Operations**
**Date:** 2026-12-12 | **Save Mode:** Hardcore (No Reverts, Ground Stations Off, Signal Required, Plasma Blackout)
**Crew:** Jebediah Kerman (CDR), Valentina Kerman (PLT), Bill Kerman (ENG), Bob Kerman (SCI)

---

## Executive Summary

`Artemis 2` launched on the maiden flight of the Gen-2 heavy-lift `Kronos 1` booster to perform the OOPS Program's first crewed landing on the Mun, deploy a Breaking Ground surface science station, complete a surface rover repair near `Buggy KJ-89D`, and return `10/10` dual-copy Mun Lowlands science experiments.

A high center-of-mass direct-ascent lander descending into a dense `ParallaxContinued` boulder field (`-12.96° S, +143.04° E`) tipped sideways on touchdown, breaking a landing leg and solar panel. All four crew survived unharmed, planted the OOPS flag, deployed the complete six-unit surface science station, and secured `20` experiments (`2×` full Mun Lowlands suites). When the damaged `Artemis 2` Service Module subsequently exploded during a sideways liftoff attempt, leaving the intact `Pandora` capsule stranded on the surface with `434` Snacks, OOPS launched the uncrewed squat wide-stance `Hermes 2` rescue lander on a second `Kronos 1` booster.

`Hermes 2` executed a pinpoint rescue landing within meters of the `Artemis 2` wreckage, embarked all four crew and all `20` science experiments, lifted off to Mun orbit, navigated a high-inclination (`21.8°`) Kerbin return via an emergency high-apoapsis plane-change recovery, refueled at `Hestia 1` while delivering Copy #1 (`549.0` Data) to the `PMA-4 'Nature'` lab, and splashed down cleanly on Kerbin.

### Mission Outcomes

| Metric | Result |
| --- | --- |
| **Crew Status** | `4/4` recovered safely (`Jeb`, `Val`, `Bill`, `Bob`) |
| **Instant Science Recovered** | `+450.9` sci (`25.6 -> 476.5` sci in bank) |
| **Orbital Lab Science Queued** | `549.0` Data loaded in `Hestia 1` `PMA-4 'Nature'` (`~2,745` sci yield) |
| **Funds** | `$1,178,136` post-recovery (`+$461,454` net on recovery) |
| **Reputation** | `683.0` (`+107.0` on recovery) |
| **Contracts Completed** | `Explore The Mun (Crew)`, `First Crewed Landing on The Mun`, `RoverConstructionContract` |
| **Active Mun Surface Asset** | Breaking Ground `Go-ob ED` + `Grand Slam` station (`4/4` power, running passively) |
| **Orbital Debris Left** | `0` (both `Kronos 1` Stage 2 cores self-deorbited; `Hermes 2` Tug impacted Mun) |

---

## Vehicles

| Vehicle | Role | Launch Booster | Key Specs |
| --- | --- | --- | --- |
| **`Artemis 2`** | Crewed Direct-Ascent Mun Lander (`Pandora` + Descent/Ascent SM + `SEQ-24` cargo) | `Kronos 1` (Flight 1) | `62.2 t` payload; `309 m/s` Stage 2 LKO reserve; `2,443 m/s` Descent Stage in LKO |
| **`Hermes 2`** | Uncrewed 4-Seat Squat Wide Rescue Lander (`Athena` + Transfer Tug) | `Kronos 1` (Flight 2) | `5.46 m` wide leg stance × `5.5 m` tall (`~1:1` ratio); `1,502 m/s` Tug + `3,373 m/s` Lander (`4.74` Mun TWR) |
| **`Kronos 1`** | Gen-2 `3.75 m` Pure-Inline Heavy Booster (Zero-Debris) | — | Stage 1: `6× Manatee` (`LF/Ox`); Stage 2: `Vulture` (`1,000 kN`, `386 s` `LCH4/Ox`) w/ smart deorbit avionics; proven `~70 t` to `100 km` LKO |

---

## Flight Chronology

### Phase 1: `Kronos 1` Maiden Flight & `Artemis 2` Launch (`07:25 – 07:38`)

`Artemis 2` rolled onto the KSC pad atop the newly qualified `Kronos 1` Gen-2 heavy launcher, carrying all four original crew aboard `Mk3B 'Pandora'`.

![Artemis 2 on the KSC launchpad atop Kronos 1](images/artemis_2_hermes_2/01_artemis2_pad.jpg)
*`Artemis 2` standing on the KSC pad prior to the maiden flight of `Kronos 1`.*

Liftoff occurred at `07:27:21` on six `Manatee` LF/Ox engines. Fairings jettisoned cleanly at `55.0 km` (`07:31:08`), and the methalox `Vulture` upper stage circularized `Artemis 2` into a `100.4 × 100.2 km` (`0.1°`) equatorial parking orbit with **`309 m/s` remaining** in Stage 2 (confirming a real `~70 t` LKO rating for `Kronos 1`).

![Kronos 1 liftoff from KSC](images/artemis_2_hermes_2/02_kronos1_liftoff.jpg)
*`Kronos 1` Flight 1 liftoff at `07:27:21`.*

![Kronos 1 Stage 2 methalox burn over Kerbin](images/artemis_2_hermes_2/03_kronos1_stage2_methalox.jpg)
*`Kronos 1` Stage 2 `Vulture` burning `LCH4/Ox` toward `100 km` LKO.*

Following payload separation, control switched to `Kronos 1` Stage 2, which executed a clean retrograde deorbit burn to uphold the Gen-2 zero-debris policy.

![Kronos 1 Stage 2 zero-debris atmospheric disposal](images/artemis_2_hermes_2/04_kronos1_stage2_deorbit.jpg)
*`Kronos 1` Stage 2 burning up cleanly in Kerbin's upper atmosphere with the Mun visible in the background.*

---

### Phase 2: Trans-Lunar Injection & Mun Capture (`07:39 – 07:50`)

With the Descent Stage armed (`2,443 m/s` Δv), `Artemis 2` performed an **`842.8 m/s` TLI burn** (`07:40:21 – 07:43:42`) followed by a `14.0 m/s` mid-course correction. On Mun SOI entry (`07:45:57`), a `9.1 m/s` Pe guard raised periapsis from `-17.9 km` to `30.0 km`, and a **`263.1 m/s` capture burn** established a `30.1 × 29.9 km` orbit. A `121.0 m/s` inclination trim brought the orbit to `13.5°` for the Mun Lowlands target (`-12.96° S, +143.04° E`), leaving `1,181 m/s` in the Descent Stage.

![Artemis 2 executing Trans-Lunar Injection over Kerbin](images/artemis_2_hermes_2/05_artemis2_tli.jpg)
*`Artemis 2` firing its `Poodle` engine during the `842.8 m/s` TLI burn over Kerbin.*

![Artemis 2 capturing into Mun orbit with Kerbin on the horizon](images/artemis_2_hermes_2/06_artemis2_mun_capture.jpg)
*Mun orbital insertion burn with Kerbin suspended above the cratered horizon.*

---

### Phase 3: Mun Descent, Tip-Over & Surface Operations (`07:51 – 09:51`)

During MechJeb Landing Guidance from `30 km`, low reaction-wheel torque (`15 kNm` on `40 t`) caused a 3-minute chase on the residual `6–10 m/s` plane-change trim until RCS (`R`) was enabled, snapping the craft onto the deorbit profile.

On final descent (`08:01`), dense `ParallaxContinued` boulders (`collisionLevel = 2`) filled the landing zone directly beneath the tall stack. Touchdown occurred softly at `08:02:42` (`-12.96° S, +143.04° E`, `1,984 m` elevation, `0.5 m/s`), but terrain slope and boulder contact began tipping the tall lander over. A manual throttle-up recovery attempt could not arrest the roll, and `Artemis 2` settled on its side, losing one landing leg and one solar array while keeping the crew cabin, science modules, and cargo bay intact.

![Artemis 2 resting sideways in the Mun Lowlands boulder field](images/artemis_2_hermes_2/07_artemis2_boulder_field.jpg)
*`Artemis 2` resting on its side amid dense `ParallaxContinued` boulders in the Mun Lowlands.*

With `434` Snacks aboard and `100%` comms via the `Iris-Mun` relay network, the crew proceeded with all planned surface objectives:

1. **Flag Planting:** All four crew posed beside the fallen lander and planted **`Artemis 2 Landing Site`** at `-12.9336° S, +143.0274° E`:
   > *"First crewed Mun landing of the OOPS Program. Crew: Jebediah, Valentina, Bill, and Bob Kerman. We came in peace, and mostly upright."*
2. **Dual-Copy Science Collection:** Collected `20` Mun Lowlands experiments (`10/10` dual-copy: Crew Report, EVA Report, EVA Science, Surface Sample, `2×` Materials Bay, Mystery Goo, Seismic, GRAVMAX, Temp, Baro) stored cleanly in two `ScienceBox` containers.
3. **Breaking Ground Station:** After recovering seven items locked by a KSP 1.12 EVA Construction (`I`-mode drop) bug from a verified backup into `SEQ-24`, Bill and Bob deployed all six surface units via standard inventory tiles: `Control Station`, `2× OX-Stat-PD` (`4/4` power), `HG-48`, `Grand Slam Passive Seismometer`, and `Go-ob ED Monitor` (deployed by Bob at `Rate=35`).
4. **Rover Repair Anomaly:** Bill welded `3× RoveMax M1` wheels, batteries, and solar panels onto `Contract Rover 2b` and manually leapfrogged the chassis toward `Zone 9F34-S` before a KSP 1.12 wheel-collider Kraken launched a wheel `2 km` away; the rover contract was cleared via the debug menu after confirming delivery and assembly.

![Jeb, Val, Bill, and Bob beside Artemis 2 and the OOPS flag](images/artemis_2_hermes_2/08_crew_and_flag.jpg)
*All four original crew with the planted OOPS flag beside the sideways `Artemis 2` lander.*

![Bill and Bob operating the Breaking Ground science station](images/artemis_2_hermes_2/09_deployed_science_station.jpg)
*Bill and Bob beside the operational Breaking Ground surface science array (`Control Station`, `2× OX-Stat-PD`, `HG-48`, `Grand Slam`, `Go-ob ED`) while running EVA science.*

At `09:51:04`, an attempt to nose `Artemis 2` upright under thrust ruptured the Service Module, destroying the propulsion stack. The `Pandora` capsule survived intact on the regolith with all four crew alive, `434` Snacks remaining, and all `20` science experiments preserved.

---

### Phase 4: `Hermes 2` Uncrewed Rescue Mission (`09:51 – 10:24`)

OOPS immediately reconfigured an uncrewed rescue vehicle — **`Hermes 2`** — engineered directly around the lessons of `Artemis 2`: a squat, wide-stance `Athena` lander (`5.46 m` leg span × `5.5 m` tall, `~1:1` aspect ratio, `3,373 m/s` Δv, `4.74` Mun TWR, `Clamp-O-Tron` on nose) paired with an `X200-32/X200-8` Transfer Tug (`1,502 m/s` Δv) atop a second `Kronos 1` booster.

![Hermes 2 night launch on Kronos 1](images/artemis_2_hermes_2/10_hermes2_night_launch.jpg)
*Uncrewed `Hermes 2` lifting off KSC at night (`09:51:15`) with `Hestia 1` and the crescent Mun overhead.*

- **Ascent & Stage 2 Disposal (`09:51 – 09:58`):** `Kronos 1` Flight 2 reached `100.2 × 100.2 km` LKO with **`510 m/s`** remaining in Stage 2, which was again manually deorbited cleanly.
- **TLI & Mun Capture (`09:58 – 10:05`):** The Transfer Tug burned **`845.3 m/s`** TLI, `14.5 m/s` MCC, `12.4 m/s` SOI Pe guard, and **`263.3 m/s`** capture into `30.4 × 30.1 km` equatorial Mun orbit.
- **Tug-Impact Disposal Dodge (`10:05 – 10:09`):** For zero debris, the Tug burned `22.6 m/s` retrograde (`Pe -5.0 km`, Mun impact) and staged off the Lander. Because the separated Lander's immediate prograde recovery burn aimed directly into the forward-drifting Tug, the operator took manual control, waited clear of the Tug, raised `Pe` to `29.4 km`, and circularized cleanly (`3,337 m/s` remaining).
- **Pinpoint Rescue Landing (`10:09 – 10:15`):** MechJeb Landing Guidance executed a single combined `114 m/s` plane change from equatorial orbit and brought `Hermes 2` down directly over the `Artemis 2` wreckage. At `47 m` radar, seeing the trajectory aimed directly onto the stranded `Artemis 2` science module, the operator disengaged autoland, throttled up to hover laterally into a clear patch of dirt just to the right, and set `Hermes 2` down upright at `1 m/s`.

![Hermes 2 landed upright next to stranded Artemis 2](images/artemis_2_hermes_2/11_hermes2_rescue_landing.jpg)
*Squat wide-stance `Hermes 2` standing upright in the boulder field meters from the stranded `Artemis 2` capsule.*

All four crew jetpacked across to `Hermes 2`, transferring Copy #1 (`10` experiments) into `Hermes 2` `ESU #1` for `Hestia 1` and Copy #2 (`10` experiments) inside `Pandora` for Kerbin recovery.

---

### Phase 5: Mun Liftoff, Kerbin Pe Save, `Hestia 1` Refuel & Splashdown (`10:24 – 10:48`)

- **Mun Liftoff & TEI (`10:24 – 10:28`):** `Hermes 2` lifted off from `2.0 km` elevation into a `30.2 × 30.1 km` (`12.9°`) Mun orbit (`1,553 m/s` remaining) and executed a **`268.1 m/s` TEI burn** targeting `Kerbin Pe 150 km`.
- **Emergency Kerbin Pe Save (`10:28 – 10:34`):** `Hermes 2` entered Kerbin SOI at `10.81 Mm × 150.0 km`, **`Inc 21.8°`**, with **`1,285 m/s`** remaining. Because `hermes_2.py` specified `eq_nearest_ad`, MechJeb placed a **`1,124.1 m/s`** inclination node directly on periapsis (`Alt 150.2 km`), which would have stranded the crew with `161 m/s`. The operator paused KSP at `Alt 811.0 km` (`~5 min` before Pe) and aborted the script. Rewriting the step to capture `Ap` inside `6,000 km` first and use `eq_highest_ad` executed cleanly:
  1. `Pe 150 km` capture (`Ap 10.81 Mm -> 6.00 Mm`): **`64.7 m/s`**
  2. `Alt 5.98 Mm` plane change (`21.8° -> 0.0°` at `eq_highest_ad`): **`125.0 m/s`** (`999 m/s` saved)
  3. `Pe 150 km` circularization: **`738.1 m/s`** -> `150.5 × 149.4 km` (`0.0°`), **`359 m/s`** remaining.
- **`Hestia 1` Rendezvous, Lab Drop & Emergency Refuel (`10:34 – 10:44`):** MechJeb Rendezvous Autopilot's default 5-orbit phasing cap burned `~300 m/s` climbing to a `268 km` phasing orbit and back down, leaving `Hermes 2` at `98 m` off `Hestia 1` with `~50 m/s` — short of the `96.5 m/s` required to deorbit from `150 km`. Using MechJeb Docking Autopilot, `Hermes 2` docked its top `Clamp-O-Tron` to `Hestia 1`, transferred **`549.0` Data** (Copy #1) into the `PMA-4 'Nature'` lab, took on **`54.0` LF / `66.0` Ox** (`164.4 m/s` Poodle Δv) from `Hestia 1`'s depot, undocked cleanly, and backed clear.
- **Deorbit, Reentry & Splashdown (`10:44 – 10:48`):** A **`93.3 m/s`** deorbit burn dropped `Pe` to `29.8 km`. At `80.0 km`, `Hermes 2` locked retrograde and separated its Service Module. `Pandora` weathered peak heating cleanly (`2,169 m/s` @ `52.6 km`), semi-deployed drogues at `14.9 km` (`313 m/s`), opened all four mains at `2.49 km` (`111 m/s`), and splashed down safely at **`6.5 m/s`** (`10:48:46`).

![Hermes 2 Pandora capsule reentering Kerbin atmosphere](images/artemis_2_hermes_2/12_hermes2_reentry.jpg)
*`Hermes 2` `Pandora` heat shield blazing through Kerbin's upper atmosphere at `40.1 km` (`2,038 m/s`) while the jettisoned Service Module trails in flames behind it.*

---

## Anomaly Summary & Engineering Lessons Learned

| Anomaly | Root Cause | Fix / Policy Adopted |
| --- | --- | --- |
| **`Artemis 2` tip-over in Mun boulder field** | Tall direct-ascent stack (`> 3:1` H:W) on sloped `ParallaxContinued` terrain (`collisionLevel = 2`) | Standardize on **`~1:1` squat wide landers** (`Hermes 2` Athena) + `150 m` radar hover checkpoint; use live `Ctrl + P` -> `Highlight Collideable Objects`. |
| **Landing Guidance 3-min trim stall** | Low RW authority (`15 kNm` on `40 t`) with RCS off | Enable RCS (`R`) before precision landings on heavy stacks; skip manual pre-landing inclination burns and let Landing Guidance perform one combined plane change from equatorial. |
| **Breaking Ground EVA items locked on ground** | KSP 1.12 bug when dropping `DeployedScience` boxes via `I`-mode construction | Always deploy Breaking Ground equipment via the normal inventory tile icon outside `I` mode. |
| **`Hermes 2` Tug-impact near-collision** | Immediate prograde lander burn after retrograde Tug-impact burn aimed straight into the drifting Tug | Offset normal or coast clear before burning prograde after a retrograde impact-stage separation. |
| **`1,124.1 m/s` Kerbin Pe plane-change node** | `hermes_2.py` used `eq_nearest_ad` instead of `eq_highest_ad` on an inclined (`21.8°`) Mun return | Always capture `Ap <= 6,000 km` at Pe and use **`eq_highest_ad`** for elliptical inclination trims. |
| **`~300 m/s` LKO rendezvous phasing penalty** | Circularizing at `Hestia 1`'s exact `150 km` altitude forced MechJeb (5-orbit cap) to climb to `268 km` | Capture returning ships into a **`120 km`** phasing orbit before engaging Rendezvous Autopilot toward `150 km` `Hestia 1`. |
| **Landing gear left deployed on Mun liftoff** | Liftoff step did not command `gear = False` | Retract landing gear (`G`) immediately on surface liftoff; carry a `Clamp-O-Tron` on all crewed landers so `Hestia 1` can act as an emergency fuel depot. |
