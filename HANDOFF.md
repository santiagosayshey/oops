# OOPS Session Handoff

## Active In-Flight & Career Decisions
- **`Hestia 1` Snacks buffer:** `891/6400` Snacks (`~124` days for 4 crew) vs **`+491.7 d`** to the live MechJeb-verified Duna window (`Y29 D107 01:00`, `990.8 m/s` from `Hestia 1`) — resupply `Hestia 1` before warping out to Duna. (`Hestia 2 Resupply Station` in `110 km` LKO is `100%` full.)
- **`Helios 2` SPH Airframe Complete (`SPH/Helios 2.craft`, `WARNINGS: none`):**
  - `64` parts, `238.7 t` wet / `84.1 t` dry, `4× AE-2 C.U.T.L.A.S.S.` (`0.80` SL TWR, `15,570 LF / 14,630 Ox`), `2× Fuel Cell Array`, `Communotron 16-S + DTS-M1`, `AG1` (4× CUTLASS mode + 2× intakes), `AG2` (2× CUTLASS toggle), `AG4` (`CRG-240` bay doors), `AG5` (Nose Docking Port), `AG6` (Fuel Cells).
  - **Control & Gear verified:** Front `2× Big-S` canards (`P`), inner `4× Straight E2` (`P`), mid-outboard `2× Stock E2` (`PR`), wingtip `2× Straight E1` (`R`), twin tail fins (`Y`). All 6 gear `0.0°` tilt/yaw, `+1.10 m` behind Wet CoM (`+0.91 m` dry), `15.4°` tail-strike, `18.5 cm` CoM shift, `SM +0.89 m` wet / `+0.69 m` dry (`Vstall 72.5 / 38.4 m/s`).
  - **Test notes:** Untick MechJeb `Utilities -> Limit Q` / `Min Throttle` when flying manually (new FSW auto-clears all 7 sticky `ThrustLimiter` flags); `CRG-240` internal `Clamp-O-Tron Sr.` cradle + Snacks payload still to add after `FT-1`.
- **New FSW & Mod Upgrades Ready (restart KSP to load `MechJeb_Island27Fix.cfg`):**
  - `fsw/spaceplane.py` (`craft.ssto_to_orbit`, `craft.land_spaceplane_at_ksc`), `fsw/reentry.py` (`deorbit_to_ksc(..., profile="spaceplane")`), `fsw/aircraft.py` (`desert_18`/`desert_36` gates, `min_agl_m=400.0` terrain floor, full 7-flag `ThrustLimiter` clear), `100 m` standard rendezvous standoff (`lint.py` enforced), and `GameData/OOPS_Patches/MechJeb_Island27Fix.cfg` fixing `Island Runway 27` coordinates.
- **`Ares 3` VAB stack complete & verified (`0` blockers, `91` parts, `130.9 t` on `Atlas 2`):**
  - `Ares 3 Lander` (`26` parts, `5.04 t` wet / `4.64 t` post-Duna-HS, `2,172 m/s` Vac, `4.17` Duna TWR, `Probodobodyne CYL` root — `0` crew / `0` relays for KARA `Explore Duna (Probe)` `Return Home`) nose-docked onto `2.5 m` Nuclear Tug (`1× NV-100 'Neptune'`, `4,559 m/s` combined / `~5,140 m/s` effective).
  - Dual `RC.stack` chutes saved in `VAB/Ares 3.craft` & `OOPS_RealChutePresets.cfg`: Stage 4 Duna (`Kevlar 12 m` `12->6 km` cut `1.2 km`, `Nylon 50 m` `5->1.5 km`), Stage 0 Kerbin (`Kevlar 3.5 m` `8->2.5 km` cut `650 m`, `Nylon 32 m` `1.2->0.8 km`).
  - **Stage 3 script reminders:** (a) select `Control From Here` on tug's upright `RC-L01` at launch (root `Probodobodyne CYL` is inverted); (b) on Duna, stage ONLY Stage 4 at `<= 450 m/s` (never unfiltered `arm_parachutes()`).

## Next Session Plan
1. **`Helios 2 FT-1` (New FSW Atmospheric Flight Test — KSC -> Island Runway -> KSC):** Restart KSP to load `MechJeb_Island27Fix.cfg` -> author thin `missions/helios_2_ft1.py` (`takeoff_runway` -> `align_approach_gate("island_09")` -> `autoland_runway("Island")` -> operator rollout check -> `takeoff_runway` -> `align_approach_gate("ksc_27")` -> `autoland_runway("KSC")`) -> verify heavy-spaceplane takeoff rotation, cruise PID stability, and wet/heavy autoland speeds (`~95 / 78 m/s`) before pushing `Helios 2` to orbit.
2. **`Helios 2` Orbital Shakedown (`FT-2`) & `Hestia 1` Snacks Resupply:** Test `craft.ssto_to_orbit()` -> `craft.rendezvous("Hestia 1")` (`100 m` standoff, manual/in-game MechJeb dock & undock) -> `craft.deorbit_to_ksc(profile="spaceplane")` -> `craft.land_spaceplane_at_ksc()`, then haul a major Snacks resupply to `Hestia 1`.
3. **`Ares 3` Flight (Stages 3–5):** Author thin `missions/ares_3_*.py` -> Stage 4 Pre-Flight Auditor -> launch for live-verified **`Y29 D107`** Duna window (`+491.7 d`, `990.8 m/s`).
4. **Backlog:** `Ares 4` (Duna Rover + Breaking Ground coaxial drone), `Odysseus 1` `3.75 m` redesign.
