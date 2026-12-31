# OOPS Session Handoff

## Recent Sessions
- **Phoenix Light FT-1 (Shelved):** Added `PHOENIX_LIGHT` spec, flap mirror fix & `phoenix_light_ft1` (95 km orbit ok, hover-burnout east of KSC); shelved.
- **Phoenix 3.75 m Body Flaps & Rules:** Shipped `PF-37F`/`PF-37A` (`Clean/Mosaic White`, `ReStock Dark`, `0–70°` flush hinges) and updated `AGENTS.md` + modding skill.
- **Phoenix Gen-3 FSW & Sizing:** Shipped `fsw/phoenix.py` (retiring `fsw/booster.py`), sized 4-tier `Phoenix` fleet (`scratch/phoenix_boosters.md`), locked `5× Vector` Light.
- **Artemis 4 Mun Tour:** Completed 12/12 Mun biomes, SCANsat & `Helios 2` crew/science return (`missions/artemis_4/report.md`); shipped predictive `warp_to` sweeps.

## Up Next
- Fix Artemis 4 science seams: `ODYSSEUS_1` `infraredTelescope` spec, `copies=2` sensor reset, and lab `Clean Experiments` (`missions/artemis_4/report.md`).
- Add single-copy subject diff to `status.py --containers` and SystemHeat Loop-ID audit to `inspect_craft.py` (plus set `VAB/Phoebe 4.craft` reactor & radiators to Loop 2).
- Store verified KSP rails-warp altitude limits and space-high/low boundaries per body in `fsw/bodies.py`, plus `--body`/`--experiment` lookups in `tools/status.py`.
- Trim main-session context overhead: compact `session_brief.py` and `oops-delegation`, export `/mnt/c` snapshots to `scratch`, and guard code greps in hooks.
- Build a dedicated orbital propellant depot before Odysseus 1's next mission (Duna), sized for 3+ full Odysseus 1 LH2 + Phoebe 4 LF/Ox refills before needing resupply.
- Build MC V7: resizable CapCom side pane with bundled fonts, Transfer Windows panel, and live 3D planet-scaling fix.
- Fold proven reusable vehicle routines (SSTOs, Helios) into fsw/ for direct reuse (launch to orbit, LKO rendezvous, return to Kerbin).
- Add optional lab-full warp pause to `fsw/warp.py` so long interplanetary coasts stop near `500` stored science for transmission.
- Fly `Explore Kerbol` probe then crewed corona dives (`< 99,000 km` Sun altitude) using a shared nuclear bus on `Titan 2` with a swappable return pod.
- Fly `Ares 5` Duna rover + coaxial drone mission to complete the `Land a rover on Duna` contract.

## Shelved
- Qualify `Phoenix Light` (`fsw/phoenix.py`, `missions/phoenix_light_ft1/`): fix ~3° east deorbit overshoot and `BRAKING` hover-burnout before pad/orbital recovery.
- Build articulating rocker-bogie rover suspension part (`ModuleWheelBogey` + twin-hinge arms) that keeps rover hulls level over rough terrain.
- Add optional VAB riser/line-length slider in `ModuleOOPSParachuteHousing.cs` so `PRS` main/drag canopies adjust line length per craft without clipping or hardcoded risers.
- Add custom `OOPS_Parts` hardware sound effects for `PRS` parachute deployment/inflation and `ALR` landing leg actuation.
- Upgrade `ALR-25/37/50` engine clusters to act like stock engine plates with interstage shrouds and lower stack nodes (toggleable on/off, default on).
