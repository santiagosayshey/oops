# OOPS Session Handoff

## Career State
- **Save rules:** Hardcore — `No Reverts`, `enableGroundStations = False` (KSC L2 50G + Iris relays), `requireSignalForControl = True`, `plasmaBlackout = True`.
- **Resources:** `2,073,582` funds | `35.0` science | `736.9` rep (`31/145` nodes unlocked — added `Precision Engineering` for `DSK`/`REKT`/`OKTO2` probes).
- **Active contracts:** None (`Live for 180 Days in Space` / `SSSixMonths`, `MoonOrbit`, `MinmusOrbit` available in Mission Control).
- **In Orbit (Equatorial LKO):**
  - **`Pollux 1`** (`520.0 × 119.6 km`, `0.1°`): uncrewed orbital tug (`Clamp-O-Tron`, `HECS`, `15.5 kNm` RW, `120` MP + `4x RV-105`, `Terrier` with `~2,600+ m/s` remaining).
  - **`Hestia 1`** (`151.0 × 146.0 km`, `0.1°`): LKO Space Station with **Jeb, Bill & Bob (Expedition 2)** + intact parked lifeboat CSM (`Poodle` safed) + **`Hestia Refit 1`** module (`PMA-4 'Nature'` Lab, restored `PPD-12 Cupola`, `6,050 EC`, **`16 / 16` working solar panels** — Bill repaired all 4 broken panels on EVA — `2,514.6 / 3,000` Snacks, `2` free `Clamp-O-Tron` ports on `PMA-MULT`).
- **Completed (`Castor 0–8`, `Pollux 1`, `Hestia 1`, `Hestia Crew 1`, `Hestia Exp 1–2`, `Hestia Refit 1` + Bill EVA repair, all archived & committed):** Full Phase 1 + Phase 2 + `FirstSpaceStation` + `SSFirstCrew` + `OrbitTwoWeeks` + `SSThreeMonths` + station refit cleared.
- **Proven craft templates:**
  - **`Hestia Crew 1.craft`:** `Castor` CSM with LES in Stage 3 core-sep (`5,148 m/s` vac, Stage 3 TWR `1.20`, zero orbital debris; jumps to `~2,850 m/s` in LKO after orbital refueling).
  - **`Hestia Depot 1.craft` (`KL-250 Heavy`):** `3× Mainsail` crossfeed heavy lifter (`245.1 t`, `1.72` TWR SL, `~4,014 m/s` vac) carrying a full locked `Rockomax Jumbo-64` orange tank (`2,880 LF / 3,520 Ox`) + `240` MP + `PMA-MULT` 5-port open-space refueling pier + expendable `Poodle` tug. *(Note: mount `Hydraulic Detachment Manifold` above side-core CoM before re-launching, or add `Sepratron I` once `Precision Propulsion` is unlocked.)*

## Completed Infrastructure Changes
- Added `suborbital_hop`, `rendezvous_target` (`LaunchToRendezvous`), post-warp `T-5..T-1` countdown logging, pad upright guard (`pitch < 60°` aborts pre-ignition), and `mj.utilities.staging` circularization autostaging to `fsw/ascent.py`.
- Added `dock_with_target` (with facing-port selection, `my_port.state == docked` check so pre-attached aft ports don't false-trigger hard-dock, and `< 200 m` `target_docking_port` lock guard) + `undock` (with `1.5 s` aft RCS back-away + `20 s` drift clearance) + target-sync / destroyed-debris guards to `fsw/rendezvous.py`.
- Updated `fsw/payload.py` to open `cargo_bays` (service bays) alongside solar panels/antennas at `70.5 km`, and `fsw/reentry.py` to close `cargo_bays` before reentry (`4x` / `2x` physics warp).
- Added fairing-below-decoupler pre-flight warning to `tools/inspect_craft.py`.
- Simplified `mc.py` to missions-only truecolor `#1e1e1e` matte charcoal + Tokyo Night TUI with auto-refreshing mission list and auto-clearing args input.

## Next Tasks (see `ROADMAP.md`)
- **`Hestia Depot 1` (`missions/hestia_depot_1.py` ready):** Previous attempt Alt+F4'd (check Tracking Station on boot — if `Hestia Depot 1` is still in orbit near `Hestia 1`, close to `60–120 m` before running `--from dock`, never `< 30 m` or `> 200 m`; if re-launching from pad, slide side-core radial decouplers above CoM in VAB and note safe tug deorbit needs a radial/normal offset or quarter-orbit coast so retrograde doesn't burn back toward the station).
- **`Artemis 1` (`MoonOrbit`):** Launch crewed CSM -> refuel to 100% (`~2,850 m/s`) at `Hestia 1`'s orange tank pier -> Mun orbit (`~1,420 m/s` direct return, or `~2,370 m/s` full round-trip back to `Hestia 1` to load Mun science into `PMA-4 'Nature'` lab for `5×` science!) -> recover at Kerbin.
- **Next tech unlock (`160` sci after `Artemis 1`):** `Precision Propulsion` (`Sepratron I` for `KL-250 Heavy` side cores) and `Specialized Control` (heavy RCS for docking heavy modules).
- **`Orion 1` (`MinmusOrbit`) & `Hestia Expedition 3` (`SSSixMonths`, 180-day stay).**
