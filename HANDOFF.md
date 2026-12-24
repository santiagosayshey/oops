# OOPS Session Handoff

## Recent Sessions
- **Planning, F-22 & MC V6:** Synced `olympus_assembly.md` (12 dual-stacked flights), drafted `f22_raptor.json`, built `mc_v6_wireframes/`, filed `ksp2_redux_eval.md`.
- **Workspace housekeeping:** Made `missions/<slug>/` self-contained, moved mod WIP to `scratch/<project>/phase*/`, cleaned `mods/` to KSP files, and dropped legacy folders.
- **Prometheus 1 FT-1B (shelved):** Failed 6/7 pad-hop runs (only Run 3 stood upright, `61.5 m` off; Run 7 slid `87.4 m`); archived `missions/prometheus_1_ft1b/report.md`.
- **ALR mounts & Olympus split:** Upgraded `ALR-25/37/50` mounts and `ALR-50` legs, surveyed KSC pads, split `Olympus` into 15 subassemblies, and added `Helios 2` bay port.

## Up Next
- Return `Hestia 1` crew (Leested, Munbro, Jouki, Lagergee) and transmit remaining lab science toward `Specialized Fuel Storage`.
- Assemble `Olympus` station in LKO per `docs/reference/olympus_assembly.md` (12 dual-stacked flights; fix `VAB/Titan 2` S1/chute staging before Flight 1).
- Implement MC V6 frontend (`mc/web/` + `GET /api/photos`) per locked decisions in `scratch/mc_v6_wireframes/README.md` after wireframe review.
- Fly `Ares 5` Duna rover + coaxial drone mission to complete the `Land a rover on Duna` contract.
- Redesign `Odysseus 1` as a `3.75 m` crewed Duna transfer architecture (`Athena 4` + orbital lab).

## Shelved
- `Prometheus 1` VTVL booster landing — failed 6/7 `FT-1B` runs (`87.4 m` slide on final run from `35%` braking gimbal); if resumed, keep `gimbal_limit = 1.0` through braking.
- `Mk3 Lander Can` (`scratch/mk3_lander/`) — paused after Phase 2 Cycles look-dev/UV QA; Phase 3 `.mu` bake, export, and KSP install remain.
- Build articulating rocker-bogie rover suspension part (`ModuleWheelBogey` + twin-hinge arms) that keeps rover hulls level over rough terrain.
- Add optional VAB riser/line-length slider in `ModuleOOPSParachuteHousing.cs` so `PRS` main/drag canopies adjust line length per craft without clipping or hardcoded risers.
- Add custom `OOPS_Parts` hardware sound effects for `PRS` parachute deployment/inflation and `ALR` landing leg actuation.
- Build Phase 4 parametric aero flap siblings `AF-37 'Kestrel'` (`3.75 m`) and `AF-75 'Condor'` (`7.5 m`) matching `AF-50` (`scratch/flaps/`).
