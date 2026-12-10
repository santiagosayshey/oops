# OOPS Session Handoff

## Career State
- **Save rules:** Hardcore — `No Reverts`, `enableGroundStations = False` (KSC L2 50G + Iris relays), `requireSignalForControl = True`, `plasmaBlackout = True`.
- **Resources:** `2,688,007` funds | `132.9` science | `725.4` rep (`30/145` nodes unlocked — added `Miniaturization` for `EVA Experiments Kit`).
- **Active contracts:** `Orbit for Two Weeks` (`2+` crew, `14d` in Kerbin orbit & return; docking to newer `Hestia 1` is safe).
- **In Orbit (Equatorial LKO):**
  - **`Pollux 1`** (`520.0 × 119.6 km`, `0.1°`): uncrewed orbital tug (`Clamp-O-Tron`, `HECS`, `15.5 kNm` RW, `120` MP + `4x RV-105`, `Terrier` with `~2,600+ m/s` remaining after `Castor 8` docked boost).
  - **`Hestia 1`** (`150.1 × 150.0 km`, `0.1°`): LKO Space Station (`PMA-2 'Quay'` + `PMA-4 'Nature'` Lab + `PMA-3 'Spectra'` + `PPD-12 Cupola` + `PMA-MULT` + `SCATTER-1` airlock + `5x Clamp-O-Tron`, `8` crew cap, `46.5 EC/s` solar, `7,200 EC`, `800` Snacks, `FreeIVA` traversable; zero debris — upper stage deorbited).
- **Completed (`Castor 0–8`, `Pollux 1`, `Hestia 1`, all archived & committed):** Full Phase 1 + Phase 2 Gemini ladder (`FirstDocking` + `DockedManeuver` cleared) + `FirstSpaceStation` cleared.
- **Proven craft template:** `Castor 6.craft` / `Castor 7.craft` (`Mk1-3` + `Clamp-O-Tron` + `LES` + `Heat Shield 2.5m` + `FL-T6000` + `X200-16` + `Poodle` on `KL-250`; `4,933 m/s` vac, `~1,500 m/s` spare in LKO).

## Completed Infrastructure Changes
- Added `suborbital_hop`, `rendezvous_target` (`LaunchToRendezvous`), post-warp `T-5..T-1` countdown logging, and `mj.utilities.staging` circularization autostaging to `fsw/ascent.py`.
- Added `dock_with_target` (`MechJeb DockingAutopilot`) + `undock` + target-sync / destroyed-debris guards to `fsw/rendezvous.py`.
- Updated `fsw/reentry.py` to `4x` (`48–72 km`) + `2x` (`<= 48 km`, `spd > 600 m/s`) physics warp.
- Simplified `mc.py` to missions-only truecolor `#1e1e1e` matte charcoal + Tokyo Night TUI with auto-refreshing mission list and auto-clearing args input.

## Next Tasks (see `ROADMAP.md`)
- **`Hestia 1` Crew #1 (`SSFirstCrew` + `OrbitTwoWeeks`):** Launch 2–3 crew in `Castor` CSM (move LES into Stage 4 for suborbital jettison, launch directly to `150 km`) to dock with `Hestia 1` (`150 km`), stay 14 days (try `FreeIVA` + `PMA-4` lab), return. (Can also bring `Pollux 1` over to dock to `Hestia 1`'s aft port.)
- **`Artemis 1` (`MoonOrbit`) & `Orion 1` (`MinmusOrbit`):** Both unlocked in Mission Control.
