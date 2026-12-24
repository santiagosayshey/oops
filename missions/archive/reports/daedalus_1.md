# OOPS Post-Mission Report: Daedalus 1 (Take 1 & Take 2)

**Maiden Autonomous Atmospheric Program, Craft Studio Engineering Pipeline & Island Airfield Round-Trip**
**Date:** 2026-12-13 | **Save Mode:** Hardcore (No Reverts, Ground Stations Off, Signal Required, Plasma Blackout)
**Vehicle:** `Daedalus 1` (Uncrewed `Mk2` Lifting-Body Science Jet, `7.89 t` wet / `5.09 t` dry, `30` parts, single `J-33 "Wheesley"`, `$44,919`)

---

## Executive Summary

`Daedalus 1` inaugurated the OOPS atmospheric flight program (`Daedalus`) and established an end-to-end engineering pipeline — from pre-build 2D/3D CAD & Wind Tunnel verification to deterministic IFR-style runway autolanding — that now applies to every future plane, shuttle, SSTO, and launch vehicle.

Before a single wheel touched pavement, KSC upgraded the **Runway** from Level 1 dirt to **Level 3** (unlimited mass/size) and the **Tracking Station** to **Level 3** (`250G` DSN), while engineering built **OOPS Craft Studio (V1–V3)**: a Svelte 5 + Three.js 3D CAD viewer parsing real KSP/ReStock `.mu` meshes, live `.craft` builds, part variants, procedural fairing shells, animated cargo/service bays, and a 5-body 144 Hz Wind Tunnel & Aero Lab — all managed directly from Mission Control (`mc.py`).

Two flights were flown on Hardcore (`No Reverts`) with zero vessel loss:
- **Take 1 (Aborted Takeoff -> Safe Manual Grass Recovery, `22:39`):** `Daedalus 1` accelerated cleanly to rotation (`48.2 m/s`) but stayed glued to KSC Runway all the way to `147.7 m/s` before beginning to drift left near the end of the strip. The operator tapped **`T` (SAS)** — our newly built instant in-game pilot takeover triggered within **`<= 0.15 s`**, releasing MechJeb cleanly without touching SAS, and the operator manually saved the aircraft on the grass near KSC (`+16.0` sci banked from `Gravity` & `Seismic` Runway scans). Compiled `MechJeb2.dll` IL inspection pinpointed the exact cause: `KRPC.MechJeb` writes raw reflection fields rather than calling `EnableAltitudeHold()` / `EnableHeadingHold()`, and MechJeb's `Drive()` loop gates **all** pitch output on `VertSpeedHoldEnabled == true` and **all** roll output on `RollHoldEnabled == true`.
- **Take 2 (Full Autonomous Success, `22:56 – 23:22`):** With `VertSpeedHoldEnabled` and `RollHoldEnabled` permanently active alongside `AltitudeHold` and `HeadingHold` — plus automatic `2.5 s` cargo-bay unshielding for `Atmospheric Fluid Spectro-Variometer` — `Daedalus 1` executed a complete **`~100 km` autonomous round-trip**: KSC Runway `09` takeoff (`48.4 m/s`) -> `Water / Flying Low` science sweep (`SC-9001R` + `Spectro-Variometer`) -> open-ocean `island_09` Approach Gate -> butter **`-0.2 m/s`** autoland on the `1.2 km` dirt Island Airfield -> `3` fresh `Shores` surface experiments -> centerline-guarded Island takeoff (`49.0 m/s`) -> straight-in `ksc_27` Approach Gate -> **`-0.3 m/s`** autoland onto KSC Runway `27` with **`507.1 / 560` LF (`90.6%`) remaining** and `30/30` parts intact.

### Mission Outcomes

| Metric | Result |
| --- | --- |
| **Mission Classification** | **Full Success** (Take 1 safe abort + IL fix; Take 2 complete autonomous KSC -> Island Airfield -> KSC round-trip) |
| **Funds** | `$2,083,879` post-recovery (`$900k` invested in Runway L3 + Tracking Station L3; `$44,365 / $44,919` (`98.8%`) recovered on KSC Runway; net Take 2 flight cost `$554` incl. `52.9` LF burned) |
| **Science** | **`777.6` banked** (**`+75.2` net sci** from `702.4`: `+16.0` Take 1 + `+59.2` Take 2; `Hestia 1` lab still holds `~244` more -> `~1,021.6` total) |
| **Reputation** | `737.0` (`+0.2`) |
| **Science Collected** | **`9` fresh experiments** across `Runway`, `Water / Flying Low`, and `Island Shores` (`Atmosphere Analysis` ×3, `Materials Study` `0.7×` Flying Low, `Gravity` ×2, `Seismic` ×2) |
| **Fuel Efficiency** | `52.9 / 560` LF burned (`9.4%` of tank) over `~100 km`, 2 takeoffs, 2 climbs, and 2 landings |
| **Touchdown Precision** | Island Runway `09`: `47.7 m/s`, `-0.2 m/s` VS (`7 s` rollout) \| KSC Runway `27`: `47.7 m/s`, `-0.3 m/s` VS (`7 s` rollout) |

---

## The Engineering Pipeline Built for Daedalus

`Daedalus 1` drove a permanent upgrade to how OOPS designs, audits, and flies vehicles:

1. **Pre-Build 2D & 3D CAD Drafting (`tools/blueprint.py`, `docs/blueprints/*.json`):**
   - Multi-polygon 4-view orthographic SVG blueprints (`Top`, `Side`, `Front`, `Cargo Bay Cutaway`) verified against `tools/parts.py`, paired with real KSP `CoMOffset`/`CoLOffset` math (`J-33 "Wheesley"` shifts its real KSP CoM `+2.30 m` forward into the fuselage).
   - Codified as a dedicated **`Draft Blueprint Author`** subagent role in `.agents/skills/oops-delegation/SKILL.md` (already used to draft both `daedalus_1` and the supersonic `Daedalus X-16 "Viper"`).
2. **OOPS Craft Studio (`studio/` + `tools/mu_parser.py` + `tools/studio_server.py` + `tools/aero_sim.py`):**
   - **V1:** Pure-Python KSP `.mu` binary mesh parser (`0` fallbacks across `1,722` indexed stock/ReStock/NearFuture parts), Svelte 5 + Three.js fixed-pivot orbit viewer (`Iso`/`Top`/`Side`/`Front`/`Rear`/`Bottom`/CoM/Part snaps, CAD crease edges, X-Ray mode, Wet/Dry CoM + CoL overlays), and live `.craft` inspection launched straight from `mc.py`'s right-hand `STUDIO · CRAFTS & DRAFTS` pane.
   - **V2:** Per-instance `ModulePartVariants` / `ModuleB9PartSwitch` / `ModuleDynamicNodes` / `ModuleJettison` shrouds, revolved `ModuleProceduralFairing` clamshell shells with unused truss hiding, and 9-sample 60/144 Hz `.mu` animations (including skinned meshes) for Cargo/Service Bays, Solar Arrays, Antennas, Magnetometers, SCANsat radars, Airbrakes, and Landing Gear.
   - **V3 (Wind Tunnel & Aero Lab):** 5-body atmosphere engine (`Kerbin`, `Laythe`, `Duna`, `Eve`, exact OPM `Tekto`), real KSP `DRAG_CUBE` / `velCurve` / `atmCurve` / `ModuleGimbal` / reaction-wheel dynamics, single-draw-call animated 3D streamlines with wing downwash & tip vortices, live pivoting control-surface & gimbal-nozzle hinges, and 144 Hz KSP-native `WASD + QE` flight controls (`T` to enter/exit).
3. **Offline Pre-Rollout `.craft` Inspection (`tools/studio_server.py --inspect-craft`):**
   - Running `--inspect-craft "SPH/Daedalus 1"` on the operator's first SPH save immediately caught **four real Hardcore issues** before launch:
     - Tight `8.2°` tail-strike margin on `LY-10` gear -> swapped to **`LY-35 Medium Landing Gear`**, jumping tail-strike clearance to **`19.2°`**.
     - `1,200` LF loaded (`10.48 t`, `48.3 m/s` stall, `42.4 cm` aft CoM shift) -> drained front adapter to `0 LF` and trimmed aft to `160 LF` (`560` LF total, `7.89 t`, `41.3 m/s` wet stall, **`-17.4 cm` forward CoM shift** as fuel burns).
     - Main gear had `Steering = Enabled` and `Brakes = 50%` -> corrected to `Steering = Disabled`, `Brakes = 100%`, nose `Brakes = 0%`, `Friction = 0.47`.
     - Verified all 7 science instruments seated cleanly inside `Mk2 Cargo Bay CRG-04`.
4. **Hardcore Flight Safety Architecture (`fsw/aircraft.py` + Pre-Flight Audit):**
   - **Instant In-Game Pilot Takeover:** Polled at `~7 Hz`; tapping **`T` (SAS)** or **`Backspace` (Abort)** inside KSP releases `AircraftAutopilot` and `AircraftApproach` within `<= 0.15 s` without zeroing manual throttle or turning off SAS.
   - **Deterministic Open-Ocean Approach Gates (`RUNWAY_GATES`):** Routes aircraft high (`1,800–2,000 m`) to a fixed standoff box straight out over open water along the extended runway centerline (`island_09` west of Island Airfield clear of the northern ridge; `ksc_27` `12 km` east of KSC completely clear of the VAB), descends and aligns wings-level, and hands off deterministically to `MechJeb.AircraftApproach`.
   - **Pre-Flight Audit Catches (8 fixes before rollout):** Added `0.1 s` kRPC 1-tick refresh guard after clearing `ctrl.sas`, blocked post-takeover `autoland()` on the ground/water, clamped ground-roll `pitch_down_limit = 0°` / `roll_limit = 2°` to prevent wheelbarrowing, added `0.25 s` reverser stow delay, added `> 12°` runway centerline alignment guard (which later saved `takeoff_island`), guarded touchdown-bounce false takeovers, and added duplicate-subject `COLLECT` dump in `fsw/science.py`.

---

## Vehicle Architecture (`SPH/Daedalus 1.craft` — 30 Parts)

| Section | Parts | Specs & Configuration |
| --- | --- | --- |
| **Nose & Avionics** | `Shock Cone Intake` -> `Mk2 to 1.25m Adapter` (`0 LF / 0 Ox`) -> `MK2 Drone Core` (Root) | `800 EC`, `3 kNm` RW, `2× Communotron 16-S`, `2× OX-STAT` |
| **Science Bay** | `Mk2 Cargo Bay CRG-04` | `Atmospheric Fluid Spectro-Variometer`, `SC-9001R Radial Science Jr.`, `GRAVMAX`, `PresMat Barometer`, `2HOT Thermometer`, `Double-C Seismic`, `Experiment Storage Unit` |
| **Core & Propulsion** | `Mk2 LF Fuselage Short` (`400 LF`) -> `Mk2 to 1.25m Adapter` (`160 LF / 0 Ox`) -> `J-33 "Wheesley"` | `7.89 t` wet / `5.09 t` dry, `120 kN` SL (`1.55` Wet TWR / `2.40` Dry), reverse thrust |
| **Aero & Control** | `2× Swept Wing Type B`, `2× Elevon 3` (`Roll`), `2× Tail Fin` horiz (`Pitch`), `1× Tail Fin` vert (`Yaw`), `2× A.I.R.B.R.A.K.E.S` (`Brakes`) | SL Wet stall `41.3 m/s` (`32.6 m/s` dry), `Vmax 298 m/s (M0.88)`, Static Margin `+0.99 m` Wet -> `+1.16 m` Dry (`STABLE`) |
| **Undercarriage** | `3× LY-35 Medium Landing Gear` (`4.05 m` wheelbase, `3.48 m` track) | Nose: steer ON, brake `0%`, friction `0.47`; Mains: steer OFF, brake `100%`, `+0.15 m` behind Wet CoM, **`19.2°` tail-strike margin** |

---

## Flight Chronology

### Take 1: Maiden Roll Abort & `MechJeb2.dll` Forensic Discovery (`22:39 – 22:41`)
- **`22:39:01 – 22:39:07` (`runway_science`):** Collected `Gravity Scan` (`+6.4 sci`) and `Seismic Scan` (`+9.6 sci`) inside the closed bay (`+16.0` sci banked on recovery). `Atmosphere Analysis` timed out (`has_data == False`) because `sensorAtmosphere` was shielded inside the closed `Mk2 Cargo Bay CRG-04`.
- **`22:39:08 – 22:39:31` (`takeoff_ksc`):** Rolled cleanly along `090°` to `48.2 m/s` (`22:39:17`), where the script fired `Rotate at 48.2 m/s -> climbing to 1800 m`. Instead of pitching up, `Daedalus 1` stayed flat on the runway for `14 s` all the way to **`147.7 m/s`**, gradually drifting left (`89.9° -> 85.4°`) toward the edge of the strip.
- **`22:39:32` (Live Takeover Save):** Operator tapped **`T` (SAS)**. `check_pilot_takeover()` fired within `<= 0.15 s`, disarmed MechJeb without touching SAS, and the operator manually flew the airframe back to a safe grass landing near KSC (`30/30` parts intact).
- **Root Cause (Compiled `MechJeb2.dll` & `KRPC.MechJeb.dll` IL Audit):**
  1. `KRPC.MechJeb` writes raw fields instead of invoking `EnableAltitudeHold()` / `EnableHeadingHold()`.
  2. Inside `MechJebModuleAirplaneAutopilot.Drive()`, **all** pitch output (`PitchPIDController`) is gated by `if (VertSpeedHoldEnabled)` even under `AltitudeHold`, and **all** roll output (`RollPIDController`) is gated by `if (RollHoldEnabled)` under `HeadingHold`. Clearing `vert_speed_hold_enabled = False` at `48.2 m/s` had completely shut off pitch authority.
  3. **Fixes applied:** Kept `vert_speed_hold_enabled = True` and `roll_hold_enabled = True` across all `AircraftAutopilot` phases in `fsw/aircraft.py`, added `not exp.has_data` warning guard in `fsw/science.py`, and wrapped `_collect_science()` in `daedalus_1.py` with a `2.5 s` cargo-bay open/close cycle so `Spectro-Variometer` unshields cleanly.

---

### Take 2: Autonomous Island Airfield Round-Trip (`22:56 – 23:22`)

#### Phase 1: Runway Science, Liftoff & `Water / Flying Low` Sweep (`22:56 – 23:02`)
- **`22:56:51 – 22:56:54`:** Cargo bay cycled open cleanly; `Atmosphere Analysis` on KSC Runway recorded (`+9.6 sci`) into `Experiment Storage Unit` (`SC-9001R` held back for `0.7×` `Flying Low`).
- **`22:57:04 – 22:59:16` (`takeoff_ksc`):** Rotated cleanly right on cue at **`48.4 m/s`**, lifted off smoothly, retracted `LY-35` gear at `47 m` AGL (`92 m/s`), and climbed steadily at `+11.9 m/s` VS / `154.5 m/s` to `1,650 m`.
- **`22:59:19 – 22:59:23` (`cruise_to_island`):** Over Kerbin's `Water` (`1,652 m`, `155 m/s`), the cargo bay opened mid-cruise and captured **`Atmosphere Analysis` (`+9.6 sci`) + single-shot `SC-9001R Materials Study` (`+14.4 sci`)** (`4` stored experiments / `33.6 sci` onboard) along with the cruise photo op.

![Daedalus 1 cruising over Kerbin Water toward Island Airfield](images/daedalus_1/01_shores_cruise.webp)
*`Daedalus 1` cruising over Kerbin's ocean at `1,650 m` (`155 m/s`) en route to the `island_09` open-ocean Approach Gate.*

#### Phase 2: `island_09` Approach Gate & Dirt-Strip Autoland (`23:02 – 23:09`)
- **`23:02:59`:** `Daedalus 1` completed descent and stabilized inside the `island_09` gate (`Alt 657 m`, `Hdg 97.9°`, `Roll 5.9°`, `110 m/s`, `10.22 km` west of Island Airfield) and handed off to `MechJeb.AircraftApproach` (`Island Runway 09`).
- **`23:03:00 – 23:07:16`:** Because `10.22 km / 657 m` sat slightly inside MechJeb's internal `~12 km / 1,450 m` IAP, MechJeb executed a calm procedure turn over open water out to `12.6 km` / `1,471 m`, then locked straight onto the `3.0°` glideslope (`56.3 m/s`, `-5.0 m/s` VS). Landing gear auto-deployed at `5.99 km` (`470 m` AGL).
- **`23:08:59 – 23:09:19` (`land_island`):** Flared cleanly over the threshold at `48.0 m/s` and touched down on the `1.2 km` dirt strip at **`47.7 m/s`, `-0.2 m/s` VS** (`30/30` parts intact). `A.I.R.B.R.A.K.E.S`, `100%` main brakes, and `Wheesley` reverse thrust halted the plane in **`7 s` (`150 m` rollout)**.
- **`23:09:19 – 23:09:23` (`island_science`):** Cargo bay cycled open and swept **3 fresh `Shores` experiments** (`Atmosphere Analysis` `+9.6`, `Gravity Scan` `+6.4`, `Seismic Scan` `+9.6` -> **`7` experiments / `~59.2` sci** stored in `Experiment Storage Unit`).

![Daedalus 1 parked on Island Airfield after autonomous landing](images/daedalus_1/02_island_airfield_landed.webp)
*`Daedalus 1` at full stop on Island Runway `09` following a `-0.2 m/s` autonomous touchdown and surface science sweep.*

#### Phase 3: Centerline Guard, Island Departure & KSC Runway `27` Return (`23:09 – 23:22`)
- **`23:09:23` (`takeoff_island` safety save):** Hard braking on the dirt strip had yawed the nose to `111.3°` (`22.0°` right of `089.3°` centerline). Our Pre-Flight Audit guard caught `22.0° > 12°` and paused cleanly on `PLAYER ACTION REQUIRED` rather than rolling off the south edge. The operator taxied the nose back onto `087°` East and pressed ENTER.
- **`23:12:28 – 23:14:59`:** Tracked straight off the Island strip (`87°`), rotated cleanly at **`49.0 m/s`** in `8 s`, gear up at `50 m` AGL, and climbed smoothly to `1,851 m` (`160 m/s`) over open water before turning northwest (`292°`) toward KSC.
- **`23:19:47` (`ksc_27` straight-in handoff):** Arrived at the `ksc_27` gate (`13.4 km` east of KSC, `1,018 m`, `272.1°`, `Roll -3.7°`). This time MechJeb skipped the procedure turn completely and dropped directly into **`Proceeding to the final approach point`**.
- **`23:21:15 – 23:22:47` (`land_ksc`):** Auto-deployed gear at `6.00 km` (`394 m` AGL), rode a steady `47.9 m/s` / `-2.4 m/s` `3.0°` glideslope over open water (zero VAB proximity), flared at `0.27 km`, and touched down on Level 3 `KSC Runway 27` at **`47.7 m/s`, `-0.3 m/s` VS**, halting cleanly in **`7 s` (`160 m` rollout)** with **`507.1 / 560` LF** still onboard.

![Daedalus 1 back on Level 3 KSC Runway after Island Airfield round-trip](images/daedalus_1/03_ksc_runway_return.webp)
*`Daedalus 1` back on `KSC Runway 27` (`30/30` parts intact, `507.1` LF remaining, `7` experiments ready for `100%` recovery).*

---

## Lessons Learned & Pipeline Upgrades for Future Missions

1. **MechJeb `AircraftAutopilot` Raw-Field Contract (Verified in `MechJeb2.dll` IL):** Never disable `vert_speed_hold_enabled` under `AltitudeHold` or `roll_hold_enabled` under `HeadingHold` via kRPC — both inner loops must remain `True` whenever MechJeb is flying.
2. **Runway Ground-Roll Centerline Steering (`fsw/aircraft.py` next pass):** `AircraftAutopilot` only steers heading via wing banking (no nosewheel steering). For heavier future SSTOs with long `1.5–2.0 km` takeoff rolls, hold `Smart A.S.S. Surface (hdg=runway, pit=0, rol=0)` up to `rotate_speed_ms`, then hand off to `AircraftAutopilot`.
3. **Smoother Rollouts & Zero-Loop Gates:**
   - Dial main gear brake torque down from `100%` to **`60–70%`** (letting `A.I.R.B.R.A.K.E.S` and reverse thrust handle high-speed deceleration) to eliminate nose-heavy braking shimmy.
   - Set Approach Gates around `13–14 km` / `1,100–1,300 m` (matching `ksc_27`, which skipped the procedure turn cleanly).
4. **Craft Studio V4 — 3D Flight-Data Recorder & Launch/Approach Replay (Planes & Rockets):**
   - Add a lightweight `1 Hz` flight-data recorder (`t, lat, lon, alt, agl, hspd, vs, hdg, pitch, roll, throttle, fuel, phase`) across both `fsw/aircraft.py` and `fsw/ascent.py` so **both aircraft flights and orbital rocket launches** can be inspected in a **Tacview-style 3D replay** (3D flight-path ribbon, runway/pad datum, glideslope/gravity-turn profile, and post-flight SVG telemetry charts) right inside Craft Studio and `mc.py`.
