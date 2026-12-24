# OOPS Post-Mission Report: Helios FT-1

**Maiden Orbital Crew SSTO Flight Test — KSC Runway 09 to LKO, Hestia 1 Dorsal Hard Dock, KRPC.Trajectories Lifting Reentry & Autonomous Runway 09 Autoland**
**Date:** 2026-12-14 | **Save Mode:** Hardcore (No Reverts, Ground Stations Off, Signal Required, Plasma Blackout)
**Vehicle:** `Helios 1` (`SPH/Helios 1`, SR-71 twin-tail double-delta Mk2/`Big-S`/`S.C.I.M.I.T.A.R.`, `46` parts, `35.57 t` studio / `35.34 t` runway wet, `$66,070`) | **Crew:** `0/6` (uncrewed Hardcore qualification)

---

## Executive Summary

`Helios FT-1` qualified OOPS's first orbital Single-Stage-to-Orbit (SSTO) crew spaceplane on Hardcore (`No Reverts`) through a complete runway-to-station-to-runway mission loop. Flown uncrewed under `MK2 Drone Core` avionics before committing the `Hestia 1` `SSOneYear` crew (`Podrod`, `Rodbree`, `Sivey`, `Doodry`), `Helios 1` proved airbreathing Mach `5.2` hypersonic ascent, simultaneous `ClosedCycle` rocket insertion, autonomous `Hestia 1` rendezvous and dorsal hard docking, depot propellant transfer, `KRPC.Trajectories`-guided single-pass lifting reentry through `plasmaBlackout`, and autonomous `KSC Runway 09` touchdown with **`46/46` parts intact** for `100%` runway recovery.

Key engineering milestones across the flight test:
- **Rapid Takeoff Iteration (`19:31 – 19:40`):** Retry #1 exposed excessive nose-down static margin (`SM +1.65 m`) on the baseline `44`-part airframe, preventing aft elevons from rotating off the runway past `114.3 m/s` and forcing a `T/SAS` abort and ocean ditch. Adding `2× Advanced Canard` (`46` parts) brought wet static margin down to **`+1.25 m`** (`+1.252 m` Wind Tunnel) and restored crisp pitch authority for Retry #2.
- **Mach `5.2` Airbreathing Speedrun & LKO Insertion (`19:40 – 19:53`):** After catching and clearing a residual MechJeb `Limit Q = 20 kPa` throttle clamp live at `1.1 km`, `Helios 1` punched Mach `1.00` in `28 s`, climbed to **`Mach 5.20`** at `17.0 km` (peaking at `2,166 K` skin temp with automatic `+3°` thermal pitch relief), executed a simultaneous single-tick `ClosedCycle` switchover, hit **MECO at `Ap 85.2 km`** (`39.5 km` alt, `491 LF / 766 Ox`), and circularized (`476.4 m/s`) into **`84.8 × 84.6 km`, `0.0°`** with **`343 m/s` stage Δv** (`190 LF / 397 Ox / 130 MP`) remaining.
- **Autonomous `Hestia 1` Dorsal Hard Dock & Refuel (`19:53 – 20:09`):** Closed from `996.6 km` over `5.54` phasing orbits to `99.1 m` (`0.06 m/s` RelV), opened the flush dorsal `Mk2 Clamp-O-Tron`, and hard-docked autonomously at **`0.22 m/s` RelV** (`20:03:11`). Topped up the central `Mk2 Rocket Fuel Fuselage` (`360 LF / 440 Ox`) from `Hestia 1`'s depot, safed and undocked cleanly as a solo vessel (`0/6` crew retained for uncrewed reentry qualification).
- **`KRPC.Trajectories` Reentry & `KSC Runway 09` Autoland (`20:09 – 20:30`):** Executed a single-pass `Pe 42.6 km` deorbit burn targeting `lat +0.04°, lon -78.31°`, handed attitude to **Stock SAS `stability_assist` at `56.0 km`** to ride safely through `plasmaBlackout` (peak reentry skin **`1,249 K`**, `917 K` cooler than ascent), broke subsonic at `14.0 km` (`lon -82.74°`), cruised `54.4 km` under airbreathing `S.C.I.M.I.T.A.R.` power to the `ksc_09` approach gate, and autolanded dead on `KSC Runway 09` centerline at **`57.7 m/s`, `-1.2 m/s` VS**, stopping in `11 s` with **`222 LF / 599 Ox / 51 MP / 1,995 EC`** remaining.

### Mission Outcomes

| Metric | Result |
| --- | --- |
| **Mission Classification** | **Full Qualification Success** (Runway 09 -> `84.8 × 84.6 km` LKO -> `Hestia 1` dorsal hard dock -> lifting reentry -> `KSC Runway 09` autoland) |
| **Crew** | `0/6` uncrewed Hardcore qualification (`MK2 Drone Core`); cleared for operational `Hestia 1` `SSOneYear` crew return (`4` crew) |
| **Airframe Recovery** | **`46/46` parts intact** on `KSC Runway 09` (`lat -0.049°, lon -74.633°`), **`100%` recovery** of `$66,070` craft |
| **Peak Thermal Loads** | Ascent peak skin: **`2,166 K`** (`15.9 km`, `Mach 5.07`, auto `+3°` pitch bump triggered at `2,154 K`); Reentry peak skin: **`1,249 K`** (`29.6 km`, `Mach 4.78`) |
| **Propellant Reserves** | LKO post-circularize: `190 LF / 397 Ox / 130 MP` (`343 m/s`); Post-reentry KSC Runway stop (after `Hestia 1` depot top-up): **`222 LF / 599 Ox / 51 MP / 1,995 EC`** |
| **Post-Mission Career State** | `$3,089,963` funds | `298.0` sci banked (`Hestia 1` lab `393.9` Data / `~1,969` sci cooking) | `766.7` rep (after unlocking `Aerospace Tech`, `Heavy Aerodynamics`, and `Experimental Aerodynamics`) |
| **Flight Telemetry Archives** | `logs/flights/helios_ft_1_20261214_194044.jsonl` (`627` samples, `10` events — takeoff to LKO); `logs/flights/helios_ft_1_20261214_201008.jsonl` (`1,234` samples, `17` events — deorbit to runway full stop) |

---

## Pre-Flight Engineering & Retry #1 Design Fix

1. **Craft Studio Wind-Tunnel & Ground-Geometry Verification (`docs/blueprints/helios_1.json` -> `SPH/Helios 1`):**
   - Built around an SR-71 twin-nacelle double-delta planform (`Big-S` wet wings + `2× AE-2B S.C.I.M.I.T.A.R.`) to keep propellant centered near the fuselage CoM: total wet-to-dry CoM travel is only **`21.7 cm`** (`Z = +0.259 m` wet -> `+0.042 m` dry).
   - Landing gear geometry (`1× LY-35` nose, `2× LY-60` wide-track nacelle mains) established a `6.90 m` wheelbase, `+2.32°` static nose-up ground stance, `+0.61 m` main-gear aft offset behind wet CoM, and `15.3°` tail-strike clearance (`Mk4 'Snoopy'` aft cone).
2. **Retry #1 Aborted Takeoff & Canard Retrofit (`19:31:22 – 19:40:33`):**
   - On the initial `44`-part rollout (`35.18 t`, static margin **`+1.65 m`**), `Helios 1` tracked `090.0°` cleanly under Smart A.S.S. Surface to the `92.5 m/s` rotation callout (`19:31:47`).
   - Upon transitioning to MechJeb `AircraftAutopilot` (`+10 m/s` VS), the aft `Big-S Elevon 1` pair lacked sufficient nose-up lever arm to unstick the nose gear against the `+1.65 m` static margin: pitch stalled at `+3.2° – +3.4°` while speed climbed to `114.3 m/s` with rightward drift (`92.4°`).
   - The operator triggered instant `T/SAS` pilot takeover at `19:31:53` (`214.3 kN` thrust), ditched safely off the east end of the runway, and returned to SPH.
   - **Fix applied:** Mounted `2× Advanced Canard` (`Pitch 100%`) symmetrically on the forward fuselage (`Z = -6.39 m`), bringing the craft to `46` parts (`35.57 t` studio / `35.34 t` runway) and pulling wet static margin down from **`+1.65 m` to `+1.252 m`** (`+1.469 m` dry, `Vstall 62.5 m/s` wet / `38.1 m/s` dry, SL `L/D 13.73`).

---

## Vehicle Architecture (`SPH/Helios 1.craft` — 46 Parts, `35.57 t` Wet)

| Subsystem | Key Parts | Mass / Propellant & Performance |
| --- | --- | --- |
| **Forward Fuselage & Crew Spine** | `Mk2 Cockpit` (Root, `15 MP`), `MK2 Crew Cabin` (`4` seats, `6` total), `MK2 Drone Core`, flush dorsal `Mk2 Clamp-O-Tron` (`75 MP`), `Mk2 Rocket Fuel Fuselage` (`360 LF / 440 Ox`) | `18.0 kNm` reaction-wheel torque; dorsal docking port shielded during atmospheric flight |
| **Service Bay & Aft Fairing** | `Mk2 Cargo Bay CRG-04` housing `2× Fuel Cell` (LFO), `Z-1k` battery (`2,100 EC` total), `S-500 Snack Tin`, `2× Stratus-V Roundified` (`40 MP`, `130 MP` total), `Communotron 16-S`; `Mk2 to 1.25m Adapter` (empty); `Mk4 'Snoopy' Nosecone` tailcone | Enclosed avionics/power/life-support core; `2× Fuel Cell` sustain orbital EC without solar drag |
| **Twin SR-71 Propulsion Nacelles** | `2× Shock Cone Intake`, `2× FL-T800`, `2× FL-T200`, `2× Engine Pre-cooler` (`80 LF`), `2× AE-2B S.C.I.M.I.T.A.R.` multimodal engines | `210 kN` SL static (`0.60` SL wet TWR); `400 kN` vac ClosedCycle; `2,140 LF / 1,540 Ox` total craft propellant (`20.32 t`) |
| **Wings & Control Surfaces** | `2× Big-S Wing Strake` (`200 LF`), `2× Big-S Delta Wing` (`600 LF`), `2× Advanced Canard` (Pitch `100%`), `2× Big-S Elevon 1` (Pitch `100%`), `2× Elevon 4` (Roll `100%`), `2× Tail Fin` canted twin tails (Yaw `100%`), `2× A.I.R.B.R.A.K.E.S` | `SM +1.252 m` wet / `+1.469 m` dry (`21.7 cm` CoM shift); SL wet `Vstall 62.5 m/s`, `L/D 13.73`; SL dry `Vstall 38.1 m/s` |
| **Orbital RCS & Landing Gear** | `4× RV-105x5` 5-way aero RCS blocks (nose + aft balanced); `1× LY-35 Medium` steerable nose gear, `2× LY-60 Large` main gear (`150%` brake, `1.15` friction) | `6.90 m` wheelbase, `+2.32°` static nose-up stance, `15.3°` tail-strike margin; clean 6-DOF dorsal docking translation |

---

## Flight Chronology (`2026-12-14`, `19:31 – 20:30`)

### Phase 1: Retry #2 Takeoff, `Limit Q` Live Catch & Mach `5.2` SSTO Ascent (`19:40 – 19:53`)
- **`19:40:43 – 19:41:28` (`preflight` / `takeoff`):** Rolled out `46`-part `Helios 1` (`35.34 t`, `LF 2,140 / Ox 1,540 / MP 130 / EC 2,099`). Started `2× Fuel Cell`, verified `Mk2 Clamp-O-Tron` shield closed, and lit both `S.C.I.M.I.T.A.R.`s in `AirBreathing` mode (`19:40:44`). Accelerated straight down KSC Runway 09 to the `92.2 m/s` rotation callout (`19:41:08`). Because `AircraftAutopilot` still rotated slowly (`+3.2° – +3.5°` pitch, slight drift to `91.7°` by `112.7 m/s`), the operator tapped `T/SAS` at `19:41:14`, smoothly rotated airborne on the new canards, and resumed automated climb at `19:41:28` (`AGL 379 m`, `117 m/s`, landing gear retracted).
- **`19:41:28 – 19:43:13`:** MechJeb `AircraftAutopilot` damped initial climb oscillations and locked onto `+10.0 m/s` VS at `206 m/s`, completing the initial climb at `1,351 m` (`Hdg 89.9°`, `19:43:13`).
- **`19:43:13 – 19:47:24` (`ssto_ascent` — `Limit Q` Catch):** Handed off to Smart A.S.S. Surface (`090°`, `+3.0°` transonic punch). Despite `100%` commanded throttle, airspeed flatlined at `201 – 206 m/s` (`Mach 0.58 – 0.60`, `1.2 -> 0.8 km`) for four minutes: MechJeb's persistent `Limit Q = 20 kPa` throttle clamp from rocket ascents was still active globally, throttling the airbreathers back to match sea-level dynamic pressure. At `19:47:24`, the operator unchecked `Limit Q` live in MechJeb Utilities; airspeed immediately surged.
- **`19:47:24 – 19:50:10` (Supersonic / Hypersonic Speedrun):**
  - **`19:47:52`:** Broke **Mach `1.00`** (`349 m/s`, `0.8 km`, `352 K` skin) just `28 s` after clearing `Limit Q`.
  - **`19:48:30`:** Crossed Mach `1.30` (`453 m/s`, `1.0 km`) and pitched up onto the `+11.0°` supersonic climb schedule, surging through Mach `2.08` (`3.9 km`), Mach `3.00` (`6.1 km`), and Mach `4.01` (`8.9 km`, `903 K`).
  - **`19:50:04`:** Hit **Mach `5.00`** (`1,478 m/s`, `15.4 km`). On the same second, skin temperature crossed `2,154 K > 2,100 K`, triggering the automatic `+3.0°` thermal relief pitch bump (`4.5° -> 7.5°`). Skin temperature peaked cleanly at **`2,166 K`** (`15.9 km`, `Mach 5.07`, `19:50:06`).
  - **`19:50:10`:** Reached **`Mach 5.20`** (`1,539 m/s`, `17.0 km`, `LF 1,125 / Ox 1,540`) and fired a simultaneous two-RPC `ClosedCycle` switchover, pitching up to `+22.0°` under `400 kN` rocket thrust.
- **`19:51:04 – 19:53:15` (MECO & LKO Circularization):** Cut engines at **MECO (`19:51:04`)** with **`Ap 85.2 km`**, `Alt 39.5 km`, `Mach 5.44` (`1,810 m/s`), peak ascent skin **`2,166 K`**, and **`491 LF / 766 Ox`** remaining. Coasted nose-prograde out of atmosphere (`70.5 km`, `Ap 84.7 km` at `19:52:23`), then executed a **`476.4 m/s`** apoapsis circularization burn (`19:52:42 – 19:53:15`) into **`84.8 × 84.6 km`, `0.0°`** with **`343 m/s` stage Δv** (`LF 190 / Ox 397 / MP 130 / EC 1,995`).

![Helios 1 in 84.8 x 84.6 km low Kerbin orbit](images/helios_ft_1/01_lko.webp)
*`Helios 1` cruising over Kerbin's sunlit limb in `84.8 × 84.6 km`, `0.0°` LKO after its maiden Mach `5.2` airbreathing-to-ClosedCycle SSTO ascent (`343 m/s` Δv remaining).*

---

### Phase 2: `Hestia 1` Rendezvous, Dorsal Hard Dock & Depot Top-Up (`19:53 – 20:09`)
- **`19:53:15 – 19:58:58` (`hestia_rendezvous`):** Starting `996.6 km` from `Hestia 1` (`151.1 × 145.5 km`, `0.1°`), MechJeb Rendezvous Autopilot matched orbital planes (`19:53:16 – 19:54:05`) and computed a `5.54`-orbit phasing intercept (`19:54:05`). Sitting at `84.8 km` capped KSP rails warp at `50×` (`~3 min` real-time phasing) before burning onto the Hohmann intercept (`19:56:55 – 19:57:04`, `Ap 149.8 km`), matching velocities at closest approach (`19:57:57 – 19:58:11`), and finishing rendezvous at **`99.1 m`, `RelV 0.06 m/s`** (`19:58:58`).
- **`19:58:58 – 20:03:13` (Dorsal Hard Dock):** Opened the dorsal `Mk2 Clamp-O-Tron` shield (`19:58:58`), paused briefly at `19:59:02`, switched control to the dorsal port, and engaged MechJeb Docking Autopilot (`0.35 m/s` speed limit) toward `Hestia 1`'s nearest facing `1.25 m` port (`19:59:03`). Translated steadily over `4 min` across the station spine, making soft contact at **`0.22 m/s` RelV** and confirming **dorsal hard dock at `20:03:11`**. Both `S.C.I.M.I.T.A.R.`s were deactivated and `Fuel Cells` shut down (`Combined LF 3,663 / Ox 4,606 / MP 2,323 / EC 7,765`).

![Helios 1 docked dorsally to Hestia 1 on Kerbin nightside](images/helios_ft_1/02_hestia_docked.webp)
*Automated HUD-free photo op (`20:03:13`) moments after `Helios 1` confirmed dorsal hard dock onto `Hestia 1` (`0.22 m/s` contact).*

![Helios 1 docked to Hestia 1 emerging into orbital sunrise](images/helios_ft_1/03_hestia_steam.jpg)
*Operator view (`20:03:49`) as `Hestia 1` and dorsally mated `Helios 1` crossed Kerbin's sunlit terminator at `150 km` altitude.*

- **`20:03:13 – 20:09:14` (Safety Guard & Depot Ops):** A buffered `Continue` signal skipped immediately past the docked handover into `undock_and_deorbit`, where `craft.require_vessel(forbid_station=True)` halted cleanly (`SAFETY ABORT: Active vessel is 'Hestia 1' (station)`), archiving the ascent Flight Replay (`helios_ft_1_20261214_194044.jsonl`, `627` samples, `10` events). During manual station ops, the operator topped up `Helios 1`'s central `Mk2 Rocket Fuel Fuselage` (`360 LF / 440 Ox`) from `Hestia 1`'s depot, kept `Helios 1` uncrewed (`0/6`) to complete the Hardcore reentry qualification first, undocked dorsally, and backed clear ventrally on RCS (`MP 118/130`).

---

### Phase 3: `KRPC.Trajectories` Deorbit, Blackout Reentry & `KSC Runway 09` Autoland (`20:09 – 20:30`)
- **`20:09:14 – 20:10:17` (`undock_and_deorbit`):** Resumed cleanly via `--from undock_and_deorbit` on solo `Helios 1` (`151.2 × 145.9 km`, `0.1°`, `EC 2,008/2,100`, `MP 118/130`). Restored root control on `Mk2 Cockpit`, closed the dorsal `Mk2 Clamp-O-Tron` shield, restarted `2× Fuel Cell`, and armed `ClosedCycle` `S.C.I.M.I.T.A.R.`s. Warped `28.0 min` to the KSC deorbit longitude window (`lon +90.4°` inside `[+90.3°, +115.3°]`, `20:10:04`), configured `KRPC.Trajectories` post-warp (`Horizon 30°/25°/15°/5°`, `always_update=True`, target `lon -72.5°`), aligned retrograde (`0.2°` error), and fired an `8 s` deorbit burn (`20:10:08 – 20:10:16`, tapering `75% -> 30% -> 12%`). Cut throttle at **`Pe 42.6 km`** with predicted impact **`lat +0.04°, lon -78.31°`** and switched both `S.C.I.M.I.T.A.R.`s immediately back to `AirBreathing` (`LF 410.4` onboard).
- **`20:10:17 – 20:12:46` (`reentry` Interface):** Warped `10.4 min` to `74.3 km`, pitched cleanly from `-74.5°` to **`+30.0°` nose-up** (`Smart A.S.S. Surface 090°`) by `72.3 km`, and entered Kerbin's atmosphere (`70.0 km`, `lon -165.05°`, `2,141 m/s`, `Mach 7.30`) at `20:11:02`.
- **`20:12:46 – 20:16:29` (Pre-Blackout Stock SAS Handoff & Peak Heating):** At **`56.0 km`** (`20:12:46`, `Mach 7.21`, `2,165 m/s`, `850 K`), disarmed Smart A.S.S. and handed attitude to **Stock SAS `stability_assist`**, holding the `+30°` belly-first profile autonomously through `plasmaBlackout`. Pitch drifted gently up to `+38.9°` (`49.0 km`) before natural aerodynamic weathercocking settled it smoothly into the hypersonic glide (`+18° -> +5°`). Entered peak heating at `42.0 km`, `Mach 5.40` (`20:15:00`) and peaked at just **`1,249 K` skin temperature** (`29.6 km`, `Mach 4.78`, `20:16:01`) — `917 K` cooler than the ascent thermal peak (`2,166 K`) and under half the Mk2/Big-S thermal limit.

![Helios 1 glowing in atmospheric reentry plasma](images/helios_ft_1/04_reentry_plasma.jpg)
*`Helios 1` cutting through nightside reentry plasma at `~38 km`, `Mach 5.1`, `~1,160 K` skin temp (`20:15:10`), holding belly-first lifting attitude under Stock SAS `stability_assist`.*

- **`20:16:29 – 20:22:29` (Post-Blackout Glide & Energy Trim):** Restored Smart A.S.S. Surface at `26.0 km`, `Mach 4.45` (`20:16:29`), crossed **subsonic (`Mach 1.00`, `295 m/s`)** at `14.0 km`, `lon -82.74°` (`20:19:13`), and ran a thermal-gated `A.I.R.B.R.A.K.E.S` bleed from `10.0 km` (`255 m/s`, `465 K`, `20:19:45`) down to `7.3 km` (`184 m/s`, `20:20:08`). Exited `reentry` at **`3.5 km`, `68 m/s` (`Mach 0.21`), `lat -1.79°, lon -80.89°`** (`20:22:29`) with `409 LF` and `51 MP` remaining, `54.4 km` west-southwest of the `ksc_09` approach gate.
- **`20:22:29 – 20:30:27` (`ksc_approach` & `KSC Runway 09` Autoland):** Engaged airbreathing `S.C.I.M.I.T.A.R.`s and cruised east-northeast (`hdg 068°`, `2,200 m -> 1,050 m`, `170 -> 110 m/s`) across `Mountains -> Highlands -> Grasslands` to the `ksc_09` IAF (`lat -0.049°, lon -76.000°`), locking wings-level on **`ksc_09`** at `20:27:04` (`Hdg 88.3°`, `Roll 5.9°`, `Alt 1,169 m`, `110 m/s`). Handed off to MechJeb `AircraftApproachAutoland` on **`KSC Runway 09`** (`3.0°` glideslope, `Vapp 78 m/s`, `Vtd 58 m/s`):
  - **`20:28:25`:** Landing gear deployed at `5.99 km`, `185 m` AGL, `68 m/s`.
  - **`20:29:58 – 20:30:00`:** Entered flare at `0.38 km`, `29 m` AGL, `58 m/s`, arresting sink rate smoothly from `-3.0 m/s` to `-1.2 m/s`.
  - **`20:30:15`:** **Touchdown on `KSC Runway 09` centerline** (`Hspd 57.7 m/s`, `VS -1.2 m/s`, `lat -0.049°, lon -74.668°`).
  - **`20:30:26`:** **Full stop on `KSC Runway 09`** (`lat -0.049°, lon -74.633°`, `11 s` braking rollout, **`46/46` parts intact**). Shut down `2× Fuel Cell`, captured HUD-free runway return photo, and saved the reentry Flight Replay (`helios_ft_1_20261214_201008.jsonl`, `1,234` samples, `17` events). Remaining on runway: **`LF 222 | Ox 599 | MP 51 | EC 1,995`**.

![Helios 1 stopped on KSC Runway 09 centerline after orbital return](images/helios_ft_1/05_ksc_runway_return.webp)
*`Helios 1` at full stop dead on `KSC Runway 09` centerline (`20:30:27`, `46/46` parts intact, `222 LF / 599 Ox` remaining) following autonomous orbital return and runway autoland.*

---

## Lessons Learned for Operational `Helios 1` Crew Flights & FSW

1. **Explicitly Clear MechJeb `limit_to_max_dynamic_pressure = False` on Aircraft & SSTO Launch:**
   - MechJeb's global `Limit Q = 20 kPa` setting persisted from earlier rocket ascents and silently capped airbreathing thrust at `Mach 0.59` for `4 min` until caught live. Update `fsw/aircraft.py` (or mission preflight) to explicitly set `ctx.mj.thrust_controller.limit_to_max_dynamic_pressure = False` (and clear acceleration/overheat limiters if appropriate) on every runway takeoff so aircraft and SSTOs always get `100%` throttle through transonic flight.
2. **Hold Smart A.S.S. Surface `pitch = +10°` Through Rotation Until `AGL > 10 m`:**
   - On heavy SSTOs (`35+ t`, `Vrot >= 90 m/s`), handing straight to MechJeb `AircraftAutopilot` at `Vrot` while wheels are still on the tarmac produced sluggish pitch-up (`+3.2° – +3.5°`) and slight yaw drift (`91.7° – 92.4°`), requiring a brief manual `T/SAS` liftoff pull on Retry #2. In `fsw/aircraft.py`'s `takeoff_runway()`, keep Smart A.S.S. Surface engaged at `pitch = +10°` (clamped by `pitch_up_limit`) and runway heading through rotation until `AGL > 10 m` (cleanly airborne), then hand off to `AircraftAutopilot` for the climb.
3. **Debounce `mc/server/runner.py` `continue_run` & Flush Stdin Between Handovers:**
   - A buffered `Continue` input during the `150 m` pre-dock pause carried straight through the post-dock handover (`20:03:13`) and immediately launched `undock_and_deorbit` while still docked to `Hestia 1` (caught cleanly by `craft.require_vessel(forbid_station=True)`). Debounce `continue_run` in Mission Control V5 (`mc/server/runner.py`) and drain any stale stdin bytes before blocking in `Mission.wait_for_player()`. Also add a `0.4 s` flush delay in `fsw/photo.py` before `Mission.__exit__` archives screenshots so end-of-mission photos (`01_helios_ksc_return.png`) are always on disk before WebP conversion.
4. **Insert Operational `Hestia 1` Flights into `>= 122 km` LKO:**
   - Parking at `84.8 km` forced `5.54` phasing orbits at Kerbin's `50×` warp ceiling (`< 120 km` threshold). Targeting `Ap 122 – 125 km` (or raising orbit above `122 km` before rendezvous) unlocks `100×` rails warp and cuts phasing real-time in half while remaining well within `Helios 1`'s propellant budget.
5. **Hardware Upgrades — `Hestia 1` Helios Docking Boom & Optional `CRG-04` Reaction Wheel:**
   - Docking `Helios 1`'s `12.3 m` wingspan flush onto `Hestia 1`'s core ports leaves tight clearance around the habitat ring and solar trusses; adding a dedicated extended **Helios Docking Boom / PMA** to `Hestia 1` will give wide wingtip clearance for routine crew rotations.
   - Optionally tuck `1× Advanced Inline Stabilizer` inside `Mk2 Cargo Bay CRG-04` (`+15 kNm` -> `33 kNm` total) to speed up orbital retrograde slews and reduce RCS monopropellant usage during long docking translations (`MP 130 -> 51` across full flight).
