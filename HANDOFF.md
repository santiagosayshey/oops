# OOPS Session Handoff

## Recent Sessions
- **Artemis 4 Mun Tour:** Flew 12/12 Mun biomes, orbital science & SCANsat (`missions/artemis_4/report.md`); shipped predictive `warp_to` biome sweeps and `ODYSSEUS_1`.
- **Artemis 4 Phoebe:** Berthed `Phoebe 4` on `Odysseus 1` (`missions/artemis_4_phoebe/report.md`); fixed `ALR-37` markers, maneuver node race, and removed drill check.
- **Science & Payload Overhaul:** Added `ScienceCapable` + `phases.do_science()` (`copies=2`, pod/docked guards), boom stow fix, `status.py --containers/--telemetry`, `PHOEBE_4`.
- **Odysseus 1 & Scatterer Fix:** Berthed `Odysseus 1` at Olympus on `Titan 2` with S2 recovery (`missions/artemis_4_odysseus/report.md`); silenced Scatterer godray spam.

## Up Next
- Fly `Helios 2` down from Olympus with Jeb, Val, Bill, Bob, and Copy #1 of the Artemis 4 Mun science, and load Copy #2 into the Olympus lab.
- Fix Artemis 4 science seams: `ODYSSEUS_1` `infraredTelescope` spec, `copies=2` sensor reset, and lab `Clean Experiments` (`missions/artemis_4/report.md`).
- Add single-copy subject diff to `status.py --containers` and SystemHeat Loop-ID audit to `inspect_craft.py` (plus set `VAB/Phoebe 4.craft` reactor & radiators to Loop 2).
- Store verified KSP rails-warp altitude limits and space-high/low boundaries per body in `fsw/bodies.py`, plus `--body`/`--experiment` lookups in `tools/status.py`.
- Trim main-session context overhead: compact `session_brief.py` and `oops-delegation`, export `/mnt/c` snapshots to `scratch`, and guard code greps in hooks.
- Build a dedicated orbital propellant depot before Odysseus 1's next mission (Duna), sized for 3+ full Odysseus 1 LH2 + Phoebe 4 LF/Ox refills before needing resupply.
- Design and flight-test a belly-first reusable single-stage rocket booster for arbitrary top-mounted payloads.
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
