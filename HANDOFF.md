# OOPS Session Handoff

## Career State
- **Save rules:** Hardcore — `No Reverts`, `enableGroundStations = False` (KSC L2 50G + Iris relays), `requireSignalForControl = True`, `plasmaBlackout = True`.
- **Resources:** `2,714,240` funds | `123.9` science | `720.3` rep (`30/145` nodes unlocked — added `Miniaturization` for `EVA Experiments Kit`).
- **Active contracts:** `Orbit for Two Weeks` (`2+` crew, `14d` in Kerbin orbit & return; note: do NOT dock to pre-contract `Pollux 1` before finishing 14d, docking to newer `Hestia 1` is safe!) + stock `Build a new orbital station around Kerbin` (`10` crew + `4,000` LF — optional/declineable).
- **In Orbit (Equatorial LKO):**
  - **`Pollux 1`** (`120.0 × 120.0 km`, `0.1°`): uncrewed orbital tug (`Clamp-O-Tron`, `HECS`, `15.5 kNm` RW, `120` MP + `4x RV-105`, `Terrier` `3,384 m/s`).
  - **`Hestia 1`** (`150.1 × 150.0 km`, `0.1°`): LKO Space Station (`PMA-2 'Quay'` + `PMA-4 'Nature'` Lab + `PMA-3 'Spectra'` + `PPD-12 Cupola` + `PMA-MULT` + `SCATTER-1` airlock + `5x Clamp-O-Tron`, `8` crew cap, `46.5 EC/s` solar, `7,200 EC`, `800` Snacks, `FreeIVA` traversable; zero debris — upper stage deorbited).
- **Completed (`Castor 0–7`, `Pollux 1`, `Hestia 1`, all archived & committed):** Full Phase 1 + Phase 2 Gemini ladder (`FirstDocking` cleared) + `FirstSpaceStation` cleared.
- **Proven craft template:** `Castor 6.craft` (`Mk1-3` + `Clamp-O-Tron` + `LES` + `Heat Shield 2.5m` + `FL-T6000` + `X200-16` + `Poodle` on `KL-250`; `4,933 m/s` vac, `~1,500 m/s` spare in LKO).

## Completed Infrastructure Changes
- Added `suborbital_hop` and `rendezvous_target` (`LaunchToRendezvous`) + `mj.utilities.staging` circularization autostaging to `fsw/ascent.py`.
- Added `dock_with_target` (`MechJeb DockingAutopilot`) + `undock` + target-sync / destroyed-debris guards to `fsw/rendezvous.py`.
- Updated `fsw/reentry.py` to `4x` (`48–72 km`) + `2x` (`<= 48 km`, `spd > 600 m/s`) physics warp.
- Simplified `mc.py` to missions-only truecolor `#1e1e1e` matte charcoal + Tokyo Night TUI with auto-refreshing mission list and auto-clearing args input.

## Next Tasks (see `ROADMAP.md`)
- **`Hestia 1` Crew #1 (`SSFirstCrew` + `OrbitTwoWeeks`):** Launch 2–3 crew in `Castor` CSM to dock with `Hestia 1` (`150 km`), stay 14 days (try `FreeIVA` + `PMA-4` lab), return. (Can also bring `Pollux 1` up from `120 km` → `150 km` to dock to `Hestia 1`'s aft port after `DockedManeuver`.)
- **`Castor 8` (`DockedManeuver`):** Dock 2 crew to `Pollux 1`, boost `Ap >= 500 km` while docked, undock & return.
- **`Artemis 1` (`MoonOrbit`) & `Orion 1` (`MinmusOrbit`):** Both now unlocked in Mission Control.
