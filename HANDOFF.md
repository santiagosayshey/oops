# OOPS Session Handoff

## Career State
- **Save rules:** Hardcore — `No Reverts`, `enableGroundStations = False` (KSC L2 50G + Iris relays), `requireSignalForControl = True`, `plasmaBlackout = True`.
- **Resources:** `2,255,610` funds | `195.0` science | `736.9` rep (`30/145` nodes unlocked).
- **Active contracts:** None (`Live for 90 Days in Space` / `SSThreeMonths` completed; unlocked `SSSixMonths`, `SSAddMorePower`, `SSAddMoreFuel`, `SSResupplyFuel`/`MP`).
- **In Orbit (Equatorial LKO):**
  - **`Pollux 1`** (`520.0 × 119.6 km`, `0.1°`): uncrewed orbital tug (`Clamp-O-Tron`, `HECS`, `15.5 kNm` RW, `120` MP + `4x RV-105`, `Terrier` with `~2,600+ m/s` remaining).
  - **`Hestia 1`** (`150.8 × 146.2 km`, `0.1°`): LKO Space Station with **Jeb, Bill & Bob (Expedition 2)** + intact parked lifeboat CSM (`Poodle` safed) + `PMA-4 'Nature'` Lab (`~1,130` Snacks left, `2,650 EC`, `8` working panels, `3` free `Clamp-O-Tron` ports on `PMA-MULT`). Lost `PPD-12 Cupola`, `2x KX-STAT-8`, and `2x SP-L 1x6` during Expedition 1's `T-31s` post-undock burn collision.
- **Completed (`Castor 0–8`, `Pollux 1`, `Hestia 1`, `Hestia Crew 1`, `Hestia Exp 1–2`, all archived & committed):** Full Phase 1 + Phase 2 + `FirstSpaceStation` + `SSFirstCrew` + `OrbitTwoWeeks` + `SSThreeMonths` cleared.
- **Proven craft template:** `Hestia Crew 1.craft` (`Castor` CSM with LES in Stage 3 core-sep -> `5,148 m/s` vac, Stage 3 TWR `1.20`, zero orbital debris).

## Completed Infrastructure Changes
- Added `suborbital_hop`, `rendezvous_target` (`LaunchToRendezvous`), post-warp `T-5..T-1` countdown logging, and `mj.utilities.staging` circularization autostaging to `fsw/ascent.py`.
- Added `dock_with_target` (with facing-port selection to prevent antipode stalls) + `undock` (with `1.5 s` aft RCS back-away + `20 s` drift clearance) + target-sync / destroyed-debris guards to `fsw/rendezvous.py`.
- Updated `fsw/payload.py` to open `cargo_bays` (service bays) alongside solar panels/antennas at `70.5 km`, and `fsw/reentry.py` to close `cargo_bays` before reentry (`4x` / `2x` physics warp).
- Simplified `mc.py` to missions-only truecolor `#1e1e1e` matte charcoal + Tokyo Night TUI with auto-refreshing mission list and auto-clearing args input.

## Next Tasks (see `ROADMAP.md`)
- **Check Mission Control** for newly unlocked station contracts (`Live for 180 Days in Space`, `Add a Power Module`, `Add a Fuel Module`, `Resupply LFO/MP`).
- **`Hestia Power & Cupola Module`:** Uncrewed robotic module adding solar/batteries + replacement `PPD-12 Cupola` + `EVA Repair Kits` for Bill (+ optional `S-1500 Snack Tin` ahead of the 180-day stay, which needs `1,620` Snacks for 3 crew!).
- **`Artemis 1` (`MoonOrbit`) & `Orion 1` (`MinmusOrbit`):** Crewed Mun & Minmus orbit contracts unlocked in Mission Control.
