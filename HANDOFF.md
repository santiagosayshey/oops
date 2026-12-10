# OOPS Session Handoff

## Career State
- **Save rules:** Hardcore — `No Reverts`, `enableGroundStations = False` (KSC L2 50G + Iris relays), `requireSignalForControl = True`, `plasmaBlackout = True`.
- **Resources:** `2,266,362` funds | `142.9` science | `730.8` rep (`30/145` nodes unlocked — added `Miniaturization` for `EVA Experiments Kit`; hired Sivey & Leested, now Level 1 alongside OG 4).
- **Active contracts:** `Orbit for Two Weeks` (14-day stay + 3-crew return completed on `Hestia Crew 1`, left active due to Contract Configurator GUID split on undock — eligible for `Alt+F12` completion or solo re-fly).
- **In Orbit (Equatorial LKO):**
  - **`Pollux 1`** (`520.0 × 119.6 km`, `0.1°`): uncrewed orbital tug (`Clamp-O-Tron`, `HECS`, `15.5 kNm` RW, `120` MP + `4x RV-105`, `Terrier` with `~2,600+ m/s` remaining).
  - **`Hestia 1`** (`150.1 × 150.0 km`, `0.1°`): LKO Space Station (`PMA-2 'Quay'` + `PMA-4 'Nature'` Lab + `PMA-3 'Spectra'` + `PPD-12 Cupola` + `PMA-MULT` + `SCATTER-1` airlock + `5x Clamp-O-Tron`, `8` crew cap, `46.5 EC/s` solar, `7,200 EC`, `~750+` Snacks, `FreeIVA` traversable; zero debris).
- **Completed (`Castor 0–8`, `Pollux 1`, `Hestia 1`, `Hestia Crew 1`, all archived & committed):** Full Phase 1 + Phase 2 Gemini ladder + `FirstSpaceStation` + `SSFirstCrew` cleared.
- **Proven craft template:** `Hestia Crew 1.craft` (`Castor` CSM with LES moved into Stage 3 core-sep for suborbital jettison -> `5,148 m/s` vac, Stage 3 TWR `1.20`, zero orbital debris).

## Completed Infrastructure Changes
- Added `suborbital_hop`, `rendezvous_target` (`LaunchToRendezvous`), post-warp `T-5..T-1` countdown logging, and `mj.utilities.staging` circularization autostaging to `fsw/ascent.py`.
- Added `dock_with_target` (`MechJeb DockingAutopilot`) + `undock` + target-sync / destroyed-debris guards to `fsw/rendezvous.py`.
- Updated `fsw/reentry.py` to `4x` (`48–72 km`) + `2x` (`<= 48 km`, `spd > 600 m/s`) physics warp.
- Simplified `mc.py` to missions-only truecolor `#1e1e1e` matte charcoal + Tokyo Night TUI with auto-refreshing mission list and auto-clearing args input.

## Next Tasks (see `ROADMAP.md`)
- **`Artemis 1` (`MoonOrbit`):** Crewed Mun orbit & return (unlocked in Mission Control).
- **`Orion 1` (`MinmusOrbit`):** Crewed Minmus orbit & return (unlocked in Mission Control).
- **`Hestia Crew 2` (`SSThreeMonths`):** 90-day stay on `Hestia 1` (great time to bring experiments for 2 Scientists in the `PMA-4` lab).
