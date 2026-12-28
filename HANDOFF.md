# OOPS Session Handoff

## Recent Sessions
- **Odysseus 1 & Scatterer Fix:** Berthed `Odysseus 1` at Olympus on `Titan 2` with S2 recovery (`missions/artemis_4_odysseus/report.md`); silenced Scatterer godray spam.
- **Helios 2 S1 Sortie:** Flew Kerbin science + Olympus lab upload (`missions/helios_2_s1/report.md`); Stage 6 fixes pending below.
- **Artemis 4 & Tooling:** Designed DRA 5.0 `Odysseus 1`, Mun 12-biome route & Olympus nuclear module (`missions/artemis_4/`); fixed drill check, Emancipator & `status.py` hook.
- **Mk3 Interior, Ladder & Reskins:** Shipped FreeIva/RPM `Mk3` interior (71 props), roof ladder, belly/anim fixes, silver Terrier & black Science/Goo skins; built `Phoebe 4`.

## Up Next
- Finish `Helios 2 S1` Stage 6 #1: redesign `fsw/science.py` (decouple from reentry, 2-box `copies=2` swap w/ pre-launch `lint.py`/pad check, passive-pod & docked drain guards).
- Finish `Helios 2 S1` Stage 6 #2: fix `fsw/payload.py` to retract deployable science booms (`Magnetometer` `ModuleDeployablePart`) in `stow_payload()` and verify shielded bays.
- Finish `Helios 2 S1` Stage 6 #3: add read-only `--containers` and `--telemetry` flags to `tools/status.py` (+ unit tests) so container checks and debriefs avoid `python -c`.
- Finish `Helios 2 S1` Stage 6 #4: document KSP `Process in Lab` copy consumption in `ksp-reference` and commit the pending session changes cleanly.
- Finish `Artemis 4` assembly: deliver `Phoebe 4` to Olympus, board `Odysseus 1` crew, and fly the Mun 12-biome tour (`missions/artemis_4/artemis_4_assembly_plan.md`).
- Build dedicated `Mk3` crew SSTO ferry (`Helios 3`) for reusable runway-to-Olympus crew rotations.
- Build MC V7: resizable CapCom side pane with bundled fonts, Transfer Windows panel, and live 3D planet-scaling fix.
- Add optional lab-full warp pause to `fsw/warp.py` so long interplanetary coasts stop near `500` stored science for transmission.
- Fly `Explore Kerbol` probe then crewed corona dives (`< 99,000 km` Sun altitude) using a shared nuclear bus on `Titan 2` with a swappable return pod.
- Fly `Ares 5` Duna rover + coaxial drone mission to complete the `Land a rover on Duna` contract.

## Shelved
- `Prometheus 1` VTVL booster landing — failed 6/7 `FT-1B` runs (`87.4 m` slide on final run from `35%` braking gimbal); if resumed, keep `gimbal_limit = 1.0` through braking.
- Build articulating rocker-bogie rover suspension part (`ModuleWheelBogey` + twin-hinge arms) that keeps rover hulls level over rough terrain.
- Add optional VAB riser/line-length slider in `ModuleOOPSParachuteHousing.cs` so `PRS` main/drag canopies adjust line length per craft without clipping or hardcoded risers.
- Add custom `OOPS_Parts` hardware sound effects for `PRS` parachute deployment/inflation and `ALR` landing leg actuation.
- Build Phase 4 parametric aero flap siblings `AF-37 'Kestrel'` (`3.75 m`) and `AF-75 'Condor'` (`7.5 m`) matching `AF-50` (`scratch/flaps/`).
- Upgrade `ALR-25/37/50` engine clusters to act like stock engine plates with interstage shrouds and lower stack nodes (toggleable on/off, default on).
