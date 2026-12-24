# OOPS Session Handoff

## Recent Sessions
- **Olympus F1–F3 & MC V6:** Docked `M03+M02`, `M04`, `M05` (power-positive), shipped SpaceX-style MC V6 Broadcast Mode, fixed spaceplane mountain handoff & `4.5°` glideslope.
- **MC V6 & Olympus prep:** Shipped MC V6 (Broadcast, 3D Ground↔Orbital, 20 Hz, `photo_ops`), added `ALR-50` to `Titan 2`, synced `olympus_assembly.md`, drafted `f22_raptor.json`.
- **Workspace housekeeping:** Made `missions/<slug>/` self-contained, moved mod WIP to `scratch/<project>/phase*/`, cleaned `mods/` to KSP files, and dropped legacy folders.
- **Prometheus 1 FT-1B (shelved):** Failed 6/7 pad-hop runs (only Run 3 stood upright, `61.5 m` off; Run 7 slid `87.4 m`); archived `missions/prometheus_1_ft1b/report.md`.

## Up Next
- Move `Helios 2` nose gear onto cockpit belly (clear of service-bay occlusion) and fly `Olympus` Flights 4–5 (`M06–M07`) + 7–8 (`M09–M10`) via `olympus_helios.py`.
- Add dynamic airbrake/RCS reentry targeting and lower chute arming (`4–5 km` + `4x` warp fix) in `fsw/reentry.py` before `Olympus` `Titan 2` Flights 9–12.
- Return `Hestia 1` crew (Leested, Munbro, Jouki, Lagergee) and transmit remaining lab science toward `Specialized Fuel Storage`.
- Fly `Ares 5` Duna rover + coaxial drone mission to complete the `Land a rover on Duna` contract.
- Redesign `Odysseus 1` as a `3.75 m` crewed Duna transfer architecture (`Athena 4` + orbital lab).

## Shelved
- `Prometheus 1` VTVL booster landing — failed 6/7 `FT-1B` runs (`87.4 m` slide on final run from `35%` braking gimbal); if resumed, keep `gimbal_limit = 1.0` through braking.
- `Mk3 Lander Can` (`scratch/mk3_lander/`) — paused after Phase 2 Cycles look-dev/UV QA; Phase 3 `.mu` bake, export, and KSP install remain.
- Build articulating rocker-bogie rover suspension part (`ModuleWheelBogey` + twin-hinge arms) that keeps rover hulls level over rough terrain.
- Add optional VAB riser/line-length slider in `ModuleOOPSParachuteHousing.cs` so `PRS` main/drag canopies adjust line length per craft without clipping or hardcoded risers.
- Add custom `OOPS_Parts` hardware sound effects for `PRS` parachute deployment/inflation and `ALR` landing leg actuation.
- Build Phase 4 parametric aero flap siblings `AF-37 'Kestrel'` (`3.75 m`) and `AF-75 'Condor'` (`7.5 m`) matching `AF-50` (`scratch/flaps/`).
