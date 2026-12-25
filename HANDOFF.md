# OOPS Session Handoff

## Recent Sessions
- **Olympus F7–F11 & FSW:** Shipped phasing/bypass lint, `250 m` standoff, closed-loop reentry, `olympus_titan.py`, `CRV-6` draft; docked `M11/M09/M10/M12/M01/M13/M15` (`11/14`).
- **Kronos 2 & Olympus F6:** Built `Kronos 2` (`ALR-37` + `4x Poodle` + `4M+2D PRS-R2`), added full B9 fuel switches to `ALR-25/37/50`, docked `M08`, and flew `olympus_kronos.py`.
- **Olympus F1–F5 & MC V6:** Docked `M03+M02` and `M04–M07` (100% power/thermal spine), shipped MC V6 Broadcast Mode, fixed spaceplane mountain handoff & `4.5°` approach.
- **MC V6 & Olympus prep:** Shipped MC V6 (Broadcast, 3D Ground↔Orbital, 20 Hz, `photo_ops`), added `ALR-50` to `Titan 2`, synced `olympus_assembly.md`, drafted `f22_raptor.json`.

## Up Next
- Fix `fsw/reentry_guidance.py` & `fsw/reentry.py` via Stage 6 (drop `1,100 K` blackout guess -> real link/control flags only; stow panels/bays before `Trajectories` deorbit).
- Lower `TITAN_2_S1.launch.min_payload_t` from `82` to `60 t` in `fsw/specs.py` for solo `M17` (`3,080 m/s` S1 suborbital).
- Fly `Olympus` Flights 12–14 solo on `Titan 2` (`M14` LFO, `M16` Methalox `100%`, `M17` LH2/Ox `100%`) via `missions/olympus_titan/olympus_titan.py`.
- Build and launch `3×` `Olympus CRV-6` lifeboats (`docs/blueprints/olympus_lifeboat.json`, `4` crew each = `12` crew) to staff `Olympus` and park redundant escape pods.
- Stagger drogue-before-main chute arming in `fsw/reentry.py` before crewed `Athena 3` / `CRV-6` flights (avoid simultaneous `22 G` semi-deploy shock).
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
