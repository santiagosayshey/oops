# OOPS Session Handoff

## Career State
- **Save rules:** Hardcore — `No Reverts`, `enableGroundStations = False` (KSC L2 50G + Iris relays), `requireSignalForControl = True`, `plasmaBlackout = True`.
- **Resources:** `900,009` funds | `246.1` science | `758.8` rep (`41/145` nodes unlocked — added `Specialized Control`, `Precision Propulsion`, `Advanced Exploration`, `Field Science`, `Storage Technology`, `Hydroponics`, `High-Power Electrics`, `Large Volume Containment`, `Very Heavy Rocketry`, `Short Term Habitation`).
- **Roster:**
  - **At KSC:** `Jeb` (Pilot), `Leested` (Scientist).
  - **On `Hestia 1` (`4` crew):** `Val` (Pilot), `Bill` (Engineer), `Bob` + `Sivey` (`2/2` Scientists in `PMA-4 'Nature'` lab).
- **Active contracts:** `CrewMun` (`Explore The Mun (Crew)` — `Fly By` done; `Land` + `Return Home` remaining for `Artemis 2`).
- **Offered contracts of interest:** `MoonLanding-Crew`, `MoonRover` (uncrewed Mun rover), `SCAN_Trivial.Mun.VisualHiRes` (`VS-1`), `MinmusOrbit`, `CrewMinmus`, `SSSixMonths` (requires launching a new `≥2`-crew vessel to dock at `Hestia 1` and rotating old crew home).
- **In Orbit (Equatorial LKO):**
  - **`Hestia 1`** (`~95 t`, `151.1 × 145.4 km`, `0.1°`): Full LKO Space Station, Lunar Propellant Depot, & `FreeIVA` Hydroponics/Centrifuge Wing:
    - **Crew:** `Val`, `Bill`, `Bob`, `Sivey` + parked lifeboat CSM (`Poodle` safed) + `Pollux 1` tug (`Terrier` safed).
    - **Modules:** Core (`PMA-2`, `PMA-4` Lab, `PMA-3`, `PMA-MULT`, `SCATTER-1`) + `Hestia Refit 1` + `Hestia Depot 1` (`Jumbo-64` orange tank refilled by `Hestia Hab 1` spare booster/tug fuel, `~3,600` LF) + **`Hestia Hab 1`** (`100% FreeIVA` wing: `PPD-F412M` illuminated hydroponics greenhouse + `6× OX-10L` solar + `PPF-C 'Coriolis'` inflatable centrifuge + `PMA-MULT` hub + `2× PAS-G 'G4RD3N'` garden domes + `3` extra open `Clamp-O-Tron`s).
    - **Resources:** `~2,362` Snacks (`40%` `SoilRecycler` cuts net burn -> `~320+` days for 4 crew), `~3,600` LF, `11,450` EC, **`~7` free `Clamp-O-Tron` ports**, `PMA-4 'Nature'` still cooking `~750+` Data (`~3,750+` science remaining).
- **Completed (all archived & committed):** `Castor 0–8`, `Pollux 1`, `Hestia 1`, `Hestia Crew 1`, `Hestia Exp 1–2`, `Hestia Refit 1`, `Hestia Depot 1`, `Pollux Tug Depot`, `Artemis 1`, **`Hestia Hab 1`**.
- **Proven craft templates:**
  - **`Artemis 1.craft` (`Artemis Block I CSM` on `KL-250`):** `81.04 t` pad, `5,056 m/s` vac (`21.66 t` / `2,772 m/s` refueled in LKO), `2× ScienceBox` hidden in `FL-T6000` bay, tucked `3× Mk2-R` + `2× Mk12-R` nose chutes under `Clamp-O-Tron`.
  - **`Hestia Hab 1.craft` (`KL-250 Heavy` w/ `4× Sepratron I`):** `215 t` pad, `4,342 m/s` vac, clean `Sepratron I` side-core sep; single-core reached `150 km` LKO + `266 km` phasing rendezvous with `498 m/s` left on core + `976 m/s` on `Poodle` tug.

## Operational Conventions & Infrastructure
- **`mc.py` upgraded (`886b5b2`):** AST step picker (replaces raw `Input`), dedicated `▶ Run` / `✓ Continue` / `✋ Take Control` <-> `▶ Give Back` / `✕ Abort & Safe` (independent kRPC disarm) control bar, plus Crew & stored experiment counts in Vessel Card.
- **Station rendezvous floor (`>= 150 m`):** Always set `distance_m >= 150.0` for `Hestia 1` rendezvous (`60 m` caused a `11.6 m` drift during heavy-stack velocity-match turn). Carry `FL-R25` (`250` MP) on heavy (`40+ t`) docking tugs.
- **Manual undocking at stations:** Always use a `wait_for_player` checkpoint for undocking/decoupling around multi-module stations (`Hestia 1`).
- **Manual rover driving:** With `ParallaxContinued` `collisionLevel = 2`, land rovers via MechJeb near `Site Alpha`, then hand over for manual boulder driving across `Alpha -> Beta -> Charlie`.
- **Contract rules:** Keep return ships undocked (`30 m` EVA station-keep) before `ReturnHome` to protect `NewVessel` GUIDs; for `CrewMun` + `MoonLanding-Crew`, the same `≥2`-crew vessel that lands must return (`Artemis CSM` + detachable wide `2.5 m` Descent Stage).

## Next Tasks (see `ROADMAP.md`)
1. **`Iris-Mun` (`3`-sat `RA-2` equatorial relay at `800 km` + `VS-1` HiRes Mun scan)** — establishes 24/7 farside Mun Comms before uncrewed `MoonRover`.
2. **`Selene 6` (`MoonRover`, uncrewed)** — `RoveMate` + `RoveMax M1` wheels + `CRSY Light Scanning Arm` + skycrane/lander (`Alpha -> Beta -> Charlie`, manual driving).
3. **`Artemis 2` (`MoonLanding-Crew` + `CrewMun`)** — standardized `Artemis CSM` (upgraded with `Wolfhound` `380 s` or proven `Poodle`) + detachable wide `2.5 m` Mun Descent Stage (`Kelus-LV` ladders + `4× LTR-2` outriggers) on `KL-250 Heavy`.
4. **Future `Orion` Minmus ISRU goal:** Unlock `Advanced Science Tech` (`550` sci — `Drill-O-Matic Jr.` + `Convert-O-Tron 125`) to pair with `PPD-F412M` (`Ore -> Snacks`) for net-positive infinite food & fuel.
