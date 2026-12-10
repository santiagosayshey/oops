# OOPS Session Handoff

## Career State
- **Save rules:** Hardcore — `No Reverts`, `enableGroundStations = False` (KSC L2 50G + Iris relays), `requireSignalForControl = True`, `plasmaBlackout = True`.
- **Resources:** `2,670,463` funds | `112.4` science | `695.5` rep (`29/145` nodes unlocked).
- **Recent R&D unlocks:** `Adv. Fuel Systems`, `Heavy Command Modules` (`Mk1-3`, `Mk2 Lander Can`, `PMA-4` lab, `PPD-12 Cupola`), `Heat Management Systems` (`2.5m Heat Shield`), `Advanced Landing` (`LT-2`, `Mk16-XL`, `Mk25`), `Propulsion Systems` (`Spark`, `Ant`). *(Next affordable: `Miniaturization` `90` sci for `EVA Experiments Kit`.)*
- **Completed this session (`Castor 0–5`, all archived & committed):**
  - `Castor 0`: Uncrewed `Mk1-3` + `Clamp-O-Tron` + `Launch Escape System` (`Docking Port` variant) in-flight Max-Q abort test (`2,517 m`, `8.7 G`, clean LES jettison & `5.4 m/s` landing).
  - `Castor 1`: `SoundBarrier` (Jeb).
  - `Castor 2`: `UpperAtmo-Crew` (`23.67 km` peak, `+8` sci Crew Report).
  - `Castor 3`: `KarmanLine-Crew` + KARA `CrewSpace` (`156.4 km` suborbital, `+15` sci Low Space Crew Report).
  - `Castor 4`: `Orbit-Crew` + KARA `CStableOrbit` (`100.2 × 100.1 km` LKO in full `Mk1-3` + `FL-T6000` CSM on `KL-250`).
  - `Castor 5`: `TwoCrew` + `OrbitOneDay` + `HighOrbit-Crew` (Jeb & Val, `1,600 × 100 km`, 1-day stay, High Space Crew Report).
- **KSC & Crew:** LaunchPad T3; VAB / Tracking / Mission Control / Astronaut Complex / R&D T2; all 4 crew (Jeb, Bill, Bob, Val) available.
- **Proven craft template:** `Castor 5.craft` (`Mk1-3` + `Clamp-O-Tron` + `LES` + `Heat Shield 2.5m` + `FL-T6000` (`LF/O`, batteries, Fuel Cell, 2x Snack Tins, science, 4x SP-L, DTS-M1, 4x RV-105 RCS) + `X200-16` + `Poodle` on `KL-250`; `4,933 m/s` vac, `~1,500 m/s` spare in LKO).

## Completed Infrastructure Changes
- Added `suborbital_hop` to `fsw/ascent.py` + `Craft.suborbital_hop(...)`.
- Updated `fsw/reentry.py` to hold `4x` physics warp (`48–72 km`) and `2x` physics warp (`<= 48 km`, `spd > 600 m/s`).
- Simplified `mc.py` to a missions-only Textual TUI (auto-refreshes `missions/*.py` every `1.5 s`, forces `COLORTERM=truecolor`, `#1e1e1e` matte charcoal + Tokyo Night palette matching `agy`, single-call KER dV readout).
- Created `ROADMAP.md` tracking the `Castor` → `Pollux` → `Hestia` → `Artemis`/`Orion` contract ladder.

## Next Tasks (see `ROADMAP.md`)
1. Decide order for Gemini Rendezvous/EVA phase (`ThreeCrew`, `CrewEVA`, `OrbitOneWeek`, `Rendezvous` all unlocked in Mission Control):
   - **Recommended:** Launch uncrewed **`Pollux 1`** (Agena docking target/tug in `120 km` equatorial LKO), then fly **`Castor 6`** (`ThreeCrew` + `CrewEVA` + `Rendezvous` with 3 crew in the `Castor 5` CSM), then **`Castor 7`** (`FirstDocking` + `DockedManeuver`).
   - **Alternative:** Fly `Castor 6` (`ThreeCrew` + `CrewEVA` + `OrbitOneWeek`) first, then build `Pollux 1`.
2. Once `FirstDocking` + `CrewEVA` complete, launch **`Hestia 1`** (`FirstSpaceStation`) and begin **`Artemis`** (crewed Mun).
