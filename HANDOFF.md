# OOPS Session Handoff

## Career State
- **Save rules:** Hardcore — `No Reverts`, `enableGroundStations = False` (KSC L2 50G + Iris relays), `requireSignalForControl = True`, `plasmaBlackout = True`.
- **Resources:** `2,687,970` funds | `1,054.8` science | `758.8` rep (`32/145` nodes unlocked — unlocked `Specialized Control` for `30 kNm` large RW, `RV-105x5` 5-way RCS, heavy RCS, `Stratus-V` MP tanks).
- **Roster:**
  - **At KSC:** `Jeb` (Pilot), `Leested` (Scientist).
  - **On `Hestia 1` (`4` crew):** `Val` (Pilot), `Bill` (Engineer), `Bob` + `Sivey` (`2/2` Scientists in `PMA-4 'Nature'` lab).
- **Active contracts:** `CrewMun` (`Explore The Mun (Crew)` — `Fly By` done; `Land` + `Return Home` remaining for `Artemis 2`).
- **Offered contracts of interest:** `MoonLanding-Crew` (unlocked by `MoonOrbit`), `MoonRover` (uncrewed Mun rover), `SCAN_Trivial.Mun.VisualHiRes` (`VS-1`), `MinmusOrbit`, `CrewMinmus`, `SSSixMonths`.
- **In Orbit (Equatorial LKO):**
  - **`Hestia 1`** (`151 × 146 km`, `0.1°`): Full LKO Space Station & Lunar Propellant Depot:
    - **Crew:** `Val`, `Bill`, `Bob`, `Sivey` + parked lifeboat CSM (`Poodle` safed) + `Pollux 1` tug (`Terrier` safed).
    - **Science Lab (`PMA-4 'Nature'`):** **`952.1 / 1,000` Data** loaded from `Artemis 1`'s `45`-experiment Mun polar drop (`~4,760` science cooking at `2×` Scientist rate with `Bob` + `Sivey`).
    - **Propellant Depot:** `Rockomax Jumbo-64` orange tank (used `~40%` refueling `Artemis 1`, plenty remaining for `Orion 1` / `Artemis 2` top-ups).
- **Completed (`Castor 0–8`, `Pollux 1`, `Hestia 1`, `Hestia Crew 1`, `Hestia Exp 1–2`, `Hestia Refit 1`, `Hestia Depot 1`, `Pollux Tug Depot`, `Artemis 1`, all archived & committed):** Full Phase 1 + Phase 2 + `OrbitTwoWeeks` + `FirstSpaceStation` + `SSFirstCrew` + `SSThreeMonths` + station refit + depot + `MoonOrbit`.
- **Proven craft templates:**
  - **`Artemis 1.craft` (`Artemis Block I CSM` on `KL-250`):** Standardized `Mk1-3` CSM (`60` parts, `81.04 t` pad, `5,056 m/s` vac; `21.66 t` / `2,772 m/s` refueled in LKO, `4× RV-105x5`, `2× ScienceBox` hidden in `FL-T6000` bay, tucked `3× Mk2-R` + `2× Mk12-R` nose chutes under `Clamp-O-Tron`, full sensor suite). Proven full Mun polar round-trip + `Hestia 1` science drop + recovery with `43 m/s` reserve.
  - **`Hestia Depot 1.craft` (`KL-250 Heavy`):** `3× Mainsail` crossfeed heavy lifter (`245.1 t`, `1.72` TWR SL, `~4,014 m/s` vac, lifts `40+ t` to `150 km` LKO).

## Operational Conventions Agreed
- **Manual undocking at stations:** Always use a `wait_for_player` checkpoint for undocking around multi-module stations like `Hestia 1` (avoids `fsw/rendezvous.py` `undock()` detaching `ports[0]`).
- **Manual rover driving:** With `ParallaxContinued` `collisionLevel = 2`, fly transfer & precision landing to `Site Alpha` via MechJeb, then hand control to the operator for manual boulder driving across `Alpha -> Beta -> Charlie`.
- **Contract `NewVessel` / `VesselParameterGroup` rules:** Do not hard-dock to `Hestia 1` on the return leg before `ReturnHome` (station-keep `30 m` and EVA transfer instead). For `CrewMun` + `MoonLanding-Crew`, the same `≥2`-crew vessel that lands on the Mun must return to Kerbin (use `Artemis CSM` + detachable wide `2.5 m` Descent Stage).

## Next Tasks (see `ROADMAP.md`)
1. **Tech unlocks (`1,054.8` science available now):**
   - `Precision Propulsion` (`160` sci — `Sepratron I` for `KL-250 Heavy` side cores, `Twitch`, `LV-601`).
   - `Advanced Exploration` (`160` sci — `Kelus-LV` ladders, `CRSY Light Scanning Arm` for rovers, `M700`).
   - `Recycling` (`90`) + `Hydroponics` (`160`) = `250` sci (`PAS-G 'G4RD3N'` garden cupola & centrifuges for `Hestia 1` food recycling).
   - Optionally `Very Heavy Rocketry` (`550` sci — `Wolfhound` `380 s` CSM engine, `Clydesdale` SLS SRBs, `Mastodon`, `Fuji` LH2) or `Large Volume Containment` (`300` sci — `3.75 m` tanks).
2. **`mc.py` TUI upgrades:** Clickable AST step picker (replaces typing `--from`), dedicated `Continue` / `Take Manual Control` <-> `Resume from <step>` / `Abort & Safe` control bar (removing raw text `Input`), live ESU/Crew/Δv header pill.
3. **`Iris-Mun` (`3`-sat `RA-2` equatorial relay at `800 km` + `VS-1` HiRes Mun scan)** -> **`Selene 6` (`MoonRover`, uncrewed)** -> **`Artemis 2` (`MoonLanding-Crew` + `CrewMun`)**.
