# OOPS Session Handoff

## Career State
- **Save rules:** Hardcore — `No Reverts`, `enableGroundStations = False` (KSC L2 50G + Iris relays), `requireSignalForControl = True`, `plasmaBlackout = True`.
- **Completed:** `Boreas 3` #2 recovered cleanly (`37` experiments).
- **Parked in orbit:** `Boreas 3` #1 (`47.7 × 18.4 km` Minmus orbit, dry).
- **Resources:** `2,034,999` funds | `33.2` science | `615.7` rep (`29/145` nodes unlocked).
- **Recent R&D unlocks:** `Adv. Fuel Systems` (`Jumbo-64`, `X200-16/32`), `Heavy Command Modules` (`Mk1-3`, `Mk2 Lander Can`, `PMA-4` lab, `PPD-12 Cupola`), `Heat Management Systems` (`2.5m Heat Shield`), `Advanced Landing` (`LT-2`, `Mk16-XL`, `Mk25`), `Propulsion Systems` (`Spark`, `Ant`).
- **KSC:** LaunchPad T3; VAB / Tracking / Mission Control / Astronaut Complex / R&D T2; all 4 crew (Jeb, Bill, Bob, Val) available.

## Completed Infrastructure Changes (committed on `main`)
- Slimmed `fsw/` (`3,577 -> 2,506` lines): re-enabled MechJeb `autowarp = True` across `ascent`, `maneuver`, `landing`, `rendezvous`; removed bespoke flight loops; moved `ScienceManager` to `tools/auto_science.py`.
- Added explicit mission staging (`craft.shed(stage)` / `with mission.step(..., craft=craft, top_stage=...)`) and explicit inter-phase warps (`craft.warp_to_soi`, `craft.warp_to_altitude`).
- Upgraded `fsw/log.py` with colored console output while keeping `logs/latest.log` plain text.
- Rebuilt `mc.py` as a Textual TUI (`textual>=8.0.0`) with persistent kRPC push streams (2 Hz), live telemetry/resources, scrollable log pane, Contracts tab, and Craft Check tab.

## Next Tasks
See `ROADMAP.md` for the full crewed & station contract progression (`Castor` → `Pollux` → `Hestia` → `Artemis` / `Orion`).
1. Start **`Castor`** Phase 1: optional uncrewed **Castor 0** (LES abort test) or **Castor 1** (`SoundBarrier`), testing `mc.py` live against KSP.
2. Follow the Mercury → Gemini contract ladder (`SoundBarrier` → `UpperAtmo-Crew` → `KarmanLine-Crew` + `CrewSpace` → `Orbit-Crew` + `CStableOrbit` → `TwoCrew` → `Pollux 1` + `Rendezvous` + `FirstDocking`).
3. Once `FirstDocking` + `CrewEVA` complete, launch **`Hestia 1`** (`FirstSpaceStation`) and begin **`Artemis`** (crewed Mun).
