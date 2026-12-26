# OOPS Session Handoff

## Recent Sessions
- **Olympus CRV-6 Commissioning:** Flew `2×` 6-crew lifeboats (`12` crew, `Mercury` deployed, `Kronos 2` `0.77`/`1.11 km` KSC, `missions/olympus_crv6/report.md`).
- **Hestia Return & Delta-V:** Returned `Hestia 1`'s 4 crew on `Helios 2` (`missions/hestia_return/report.md`); replaced BFS fuel walker with single-RPC MechJeb `stage_stats`.
- **Olympus CRV-6 FT-1/2:** Proved `CRV-6` (`6.05 g`) & `Kronos 2` `4× Poodle` (`0.94 km` KSC, `missions/olympus_crv6_ft2/report.md`); shipped subsonic drogue gate & chute warp.
- **Aphrodite 1 & FSW:** Flew Eve/Gilly surveys & landing (`missions/aphrodite_1/report.md`); shipped solar-dive, staggered-chute, and lint rules.

## Up Next
- Restart `Mk3 Lander Can` mod (`scratch/mk3_lander/`) from concept using ReStock `Mk2` Lander Can exterior/IVA textures as baseline, beefed up for a 3-seat mining lander.
- Add a dedicated nuclear fuel processing and storage module (`Whirlijig` + uranium drums) to `Olympus` for reusable nuclear servicing.
- Design and assemble `Odysseus 1` at `Olympus` with nose `CRV-6` lifeboat and `Mk3` mining lander; run a Mun shakedown (12 untouched biomes) before Duna.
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
