# OOPS Session Handoff

## Recent Sessions
- **Olympus F13–F14 & Ascent:** Docked `M16`/`M17` (`14/14` complete; `Titan 2` `2.65`/`2.37 km` from KSC), added suborbital S1 drop & stock pad dV, reconned `Explore Kerbol`.
- **Olympus F7–F12 & FSW:** Shipped phasing/bypass lint, `250 m` standoff, closed-loop reentry + east bias/retro gate, `olympus_titan.py`, `CRV-6` draft; docked `F7–F12` (`12/14`).
- **Kronos 2 & Olympus F6:** Built `Kronos 2` (`ALR-37` + `4x Poodle` + `4M+2D PRS-R2`), added full B9 fuel switches to `ALR-25/37/50`, docked `M08`, and flew `olympus_kronos.py`.
- **Olympus F1–F5 & MC V6:** Docked `M03+M02` and `M04–M07` (100% power/thermal spine), shipped MC V6 Broadcast Mode, fixed spaceplane mountain handoff & `4.5°` approach.

## Up Next
- Fly `Explore Kerbol` probe then crewed corona dives (`< 99,000 km` Sun altitude) using a shared nuclear bus on `Titan 2` with a swappable return pod.
- Build and launch `3×` `Olympus CRV-6` lifeboats (`docs/blueprints/olympus_lifeboat.json`, `4` crew each = `12` crew) to staff `Olympus` and park redundant escape pods.
- Stagger drogue-before-main chute arming in `fsw/reentry.py` before crewed `Athena 3` / `CRV-6` / `Explore Kerbol` flights (avoid simultaneous `22 G` semi-deploy shock).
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
- Upgrade `ALR-25/37/50` engine clusters to act like stock engine plates with interstage shrouds and lower stack nodes (toggleable on/off, default on).
