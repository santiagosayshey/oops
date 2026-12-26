# OOPS Session Handoff

## Recent Sessions
- **Aphrodite 1 & FSW:** Flew Eve/Gilly surveys & landing (`missions/aphrodite_1/report.md`); shipped solar-dive, staggered-chute, fuel-graph dV, and lint rules.
- **Olympus F13–F14 & Ascent:** Docked `M16`/`M17` (`14/14` complete; `Titan 2` `2.65`/`2.37 km` from KSC), added suborbital S1 drop & stock pad dV, reconned `Explore Kerbol`.
- **Olympus F7–F12 & FSW:** Shipped phasing/bypass lint, `250 m` standoff, closed-loop reentry + east bias/retro gate, `olympus_titan.py`, `CRV-6` draft; docked `F7–F12` (`12/14`).
- **Kronos 2 & Olympus F6:** Built `Kronos 2` (`ALR-37` + `4x Poodle` + `4M+2D PRS-R2`), added full B9 fuel switches to `ALR-25/37/50`, docked `M08`, and flew `olympus_kronos.py`.

## Up Next
- Build and launch `3×` `Olympus CRV-6` lifeboats (`docs/blueprints/olympus_lifeboat.json`, `4` crew each = `12` crew) to staff `Olympus` and begin station operations.
- Return and retire the `Hestia 1` crew (Leested, Munbro, Jouki, Lagergee) via `Helios 1` (remaining lab data too slow to finish).
- Add a dedicated nuclear fuel processing and storage module (`Whirlijig` + uranium drums) to `Olympus` for reusable nuclear servicing.
- Design and assemble `Odysseus 1` (`3.75 m` curved nuclear mothership: `Pilgrim`, `Fate`, `Emancipator`) at `Olympus` for a crewed Duna shakedown + uncrewed lander test.
- Build MC V7: resizable CapCom side pane with bundled fonts, Transfer Windows panel, and live 3D planet-scaling fix.
- Add optional lab-full warp pause to `fsw/warp.py` so long interplanetary coasts stop near `500` stored science for transmission.
- Fly `Explore Kerbol` probe then crewed corona dives (`< 99,000 km` Sun altitude) using a shared nuclear bus on `Titan 2` with a swappable return pod.
- Fly `Ares 5` Duna rover + coaxial drone mission to complete the `Land a rover on Duna` contract.

## Shelved
- `Prometheus 1` VTVL booster landing — failed 6/7 `FT-1B` runs (`87.4 m` slide on final run from `35%` braking gimbal); if resumed, keep `gimbal_limit = 1.0` through braking.
- `Mk3 Lander Can` (`scratch/mk3_lander/`) — paused after Phase 2 Cycles look-dev/UV QA; Phase 3 `.mu` bake, export, and KSP install remain.
- Build articulating rocker-bogie rover suspension part (`ModuleWheelBogey` + twin-hinge arms) that keeps rover hulls level over rough terrain.
- Add optional VAB riser/line-length slider in `ModuleOOPSParachuteHousing.cs` so `PRS` main/drag canopies adjust line length per craft without clipping or hardcoded risers.
- Add custom `OOPS_Parts` hardware sound effects for `PRS` parachute deployment/inflation and `ALR` landing leg actuation.
- Build Phase 4 parametric aero flap siblings `AF-37 'Kestrel'` (`3.75 m`) and `AF-75 'Condor'` (`7.5 m`) matching `AF-50` (`scratch/flaps/`).
- Upgrade `ALR-25/37/50` engine clusters to act like stock engine plates with interstage shrouds and lower stack nodes (toggleable on/off, default on).
