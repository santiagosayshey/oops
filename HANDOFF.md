# OOPS Session Handoff

## Career State
- **Save rules:** Hardcore — `No Reverts`, `enableGroundStations = False` (KSC L2 50G + Iris relays), `requireSignalForControl = True`, `plasmaBlackout = True`.
- **Resources:** `1,962,341` funds | `35.0` science | `736.9` rep (`31/145` nodes unlocked — added `Precision Engineering` for `DSK`/`REKT`/`OKTO2` probes).
- **Roster:** OG 4 (`Jeb`, `Val`, `Bill`, `Bob`) + hired Level 1 Scientists `Sivey` & `Leested`.
- **Active contracts:** None (`MoonOrbit`, `MinmusOrbit`, `CrewMun`, `CrewMinmus`, `SSSixMonths` available in Mission Control).
- **In Orbit (Equatorial LKO):**
  - **`Hestia 1`** (`74.4 t`, `151.4 × 145.7 km`, `0.1°`): Full LKO Space Station & Lunar Propellant Depot:
    - **Crew:** `Jeb`, `Bill`, `Bob` (Expedition 2) + parked lifeboat CSM (`Poodle` safed).
    - **Modules:** Core (`PMA-2 'Quay'`, `PMA-4 'Nature'` Lab, `PMA-3 'Spectra'`, `PMA-MULT`, `SCATTER-1`) + **`Hestia Refit 1`** (restored `PPD-12 Cupola`, `S-1500` Snacks, `4× KX-STAT-8`, `4× B-800`, `SEQ-3` EVA kits) + **`Hestia Depot 1`** (full `Rockomax Jumbo-64` orange tank `2,880 LF / 3,520 Ox` — **unlock LF/Ox flow arrows on the Jumbo-64 when refueling `Artemis`** — + `PMA-MULT` 5-port refueling pier) + **`Pollux 1`** orbital tug parked on the aft axial port (`Terrier` safed).
    - **Live Telemetry:** `3,333 / 4,320` LF | `4,074 / 5,280` Ox | `408.5 / 730.0` MP | `2,507.6 / 3,000.0` Snacks | `7,900 / 7,900` EC | **`16+` working solar panels** (all broken panels repaired by Bill) | **`5` free `Clamp-O-Tron` ports** (`1` on station hub + `4` radial on depot pier).
- **Completed (`Castor 0–8`, `Pollux 1`, `Hestia 1`, `Hestia Crew 1`, `Hestia Exp 1–2`, `Hestia Refit 1`, `Hestia Depot 1`, `Pollux Tug Depot`, all archived & committed):** Full Phase 1 + Phase 2 + `FirstSpaceStation` + `SSFirstCrew` + `OrbitTwoWeeks` + `SSThreeMonths` + station refit + `74.4 t` orbital propellant depot complete.
- **Proven craft templates:**
  - **`Hestia Crew 1.craft`:** `Castor` CSM with LES in Stage 3 core-sep (`5,148 m/s` vac, Stage 3 TWR `1.20`, zero debris; jumps to `~2,850 m/s` in LKO after refueling at `Hestia 1`).
  - **`Hestia Depot 1.craft` (`KL-250 Heavy`):** `3× Mainsail` crossfeed heavy lifter (`245.1 t`, `1.72` TWR SL, `~4,014 m/s` vac, lifts `40+ t` to `150 km` LKO; mount `Hydraulic Detachment Manifold` above side-core CoM or add `Sepratron I` once `Precision Propulsion` is unlocked).

## Completed Infrastructure Changes
- `fsw/ascent.py`: Added `suborbital_hop`, `rendezvous_target` (`LaunchToRendezvous`), post-warp `T-5..T-1` countdown logging, pad upright guard (`pitch < 60°` aborts pre-ignition), and `mj.utilities.staging` circularization autostaging.
- `fsw/rendezvous.py`: Added `dock_with_target` (facing-port selection, optional explicit `my_port`/`tgt_port`, `my_port.state == docked` check, `< 200 m` `target_docking_port` lock guard) + `undock` (`1.5 s` aft RCS back-away + `20 s` drift clearance).
- `fsw/payload.py` & `fsw/reentry.py`: Auto-open `cargo_bays` at `70.5 km` alongside panels/antennas, and close `cargo_bays` before reentry (`4x` / `2x` physics warp).
- `tools/inspect_craft.py` & `ksp-reference`: Added fairing-below-decoupler pre-flight warning.
- `mc.py`: Simplified to missions-only truecolor `#1e1e1e` matte charcoal + Tokyo Night TUI.

## Next Tasks (see `ROADMAP.md`)
- **`Artemis 1` (`MoonOrbit`):** Launch crewed CSM -> refuel to 100% (`~2,850 m/s`) at `Hestia 1`'s orange tank pier -> Mun orbit (`~1,420 m/s` direct return, or `~2,370 m/s` full round-trip back to `Hestia 1` to drop Mun science into `PMA-4 'Nature'` lab for `5×` science!) -> recover at Kerbin.
- **Tech unlocks after `Artemis 1` (`160` sci each):** `Precision Propulsion` (`Sepratron I` for `KL-250 Heavy` side cores) and `Specialized Control` (`30 kNm` large RW + heavy RCS blocks for docking heavy ships).
- **Future `fsw/` improvements to consider:** Bump MechJeb maneuver `lead_time` for heavy stacks (`~15–20 s`), and enforce a quarter-orbit coast or normal/radial offset before expendable tug deorbit burns near stations.
- **`Orion 1` (`MinmusOrbit`), `Artemis 2` (`MoonLanding-Crew` + `CrewMun`), and `Hestia Expedition 3` (`SSSixMonths`).**
