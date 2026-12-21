# OOPS Session Handoff

## Active In-Flight & Career Decisions
- **`Hestia 1` Snacks buffer:** `891/6400` Snacks (`~124` days for 4 crew) vs **`+491.7 d`** to the live MechJeb-verified Duna window (`Y29 D107 01:00`, `990.8 m/s` from `Hestia 1`) — resupply `Hestia 1` before warping out to Duna. (`Hestia 2 Resupply Station` in `110 km` LKO is `100%` full.)
- **New Custom Wing Mods (restart KSP to load):**
  - 4-part `OOPS_Parts` **Big-S Wing Connector** family (`Type A 6m`, `Type B 3x6m`, `Type C 3.75m`, `Type D 1.88x3.75m`) exported to `GameData/OOPS_Parts/Parts/bigs_wings/` with orthogonal `B9PartSwitch` `Edge Style` (`Curved LE` / `Flat LE` / `Flat Slab`) + `Finish` (`Shuttle White` / `Dark Thermal`).
  - Stock Big-S `Dark Thermal` `B9PartSwitch` patch (`GameData/OOPS_Patches/BigS_DarkThermal.cfg` + `ShuttleWings_Dark.png`) covering all 5 stock Big-S parts. After restarting KSP, run `.venv/bin/python tools/parts.py --rebuild` to index them.
- **`Ares 3` VAB stack complete & verified (`0` blockers, `91` parts, `130.9 t` on `Atlas 2`):**
  - `Ares 3 Lander` (`26` parts, `5.04 t` wet / `4.64 t` post-Duna-HS, `2,172 m/s` Vac, `4.17` Duna TWR, `Probodobodyne CYL` root — `0` crew / `0` relays for KARA `Explore Duna (Probe)` `Return Home`) nose-docked onto `2.5 m` Nuclear Tug (`1× NV-100 'Neptune'`, `4,559 m/s` combined / `~5,140 m/s` effective).
  - Dual `RC.stack` chutes saved in `VAB/Ares 3.craft` & `OOPS_RealChutePresets.cfg`: Stage 4 Duna (`Kevlar 12 m` `12->6 km` cut `1.2 km`, `Nylon 50 m` `5->1.5 km`), Stage 0 Kerbin (`Kevlar 3.5 m` `8->2.5 km` cut `650 m`, `Nylon 32 m` `1.2->0.8 km`).
  - **Stage 3 script reminders:** (a) select `Control From Here` on tug's upright `RC-L01` at launch (root `Probodobodyne CYL` is inverted); (b) on Duna, stage ONLY Stage 4 at `<= 450 m/s` (never unfiltered `arm_parachutes()`); `fsw/reentry.py` already skips spent `cut` chutes (`7eb84c7`).

## Deferred Architecture Review (Post-Cleanup)
- **Bespoke non-MechJeb code in `fsw/`:** Decide what to keep, slim, or remove in `airless_liftoff_to_orbit`, `deorbit_to_ksc` / `reenter_and_land`, `ascent.py` hold-down ramp, and `rendezvous.py` RCS backaway (`fsw/hopper.py` is explicitly approved to keep).
- **Planes & SSTO program reset:** Decide on tearing down `fsw/aircraft.py` for a clean fresh start.

## Next Session Plan
1. **Restart KSP & Finish `Helios 2` SPH Build + `Hestia 1` Snacks Resupply:** Inspect the new Big-S Wing Connectors & `Dark Thermal` finish in SPH -> finish `Helios 2` ([docs/blueprints/helios_2.json](file:///home/schau/code/ksp/docs/blueprints/helios_2.json)) -> flight-test and fly a major Snacks resupply to `Hestia 1`.
2. **`Ares 3` Flight (Stages 3–5):** Author thin `missions/ares_3_*.py` -> Stage 4 Pre-Flight Auditor -> launch for live-verified **`Y29 D107`** Duna window (`+491.7 d`, `990.8 m/s`).
3. **Backlog:** `Ares 4` (Duna Rover + Breaking Ground coaxial drone), `Odysseus 1` `3.75 m` redesign.
