# OOPS Session Handoff

## Career State
- **Save rules:** Hardcore — `No Reverts`, `enableGroundStations = False` (KSC L2 50G + Iris relays), `requireSignalForControl = True`, `plasmaBlackout = True`.
- **Resources:** `381,472` funds (`+$108k` pending from `ResourceLoRes` background scan) | `542.1` science (`7.9` from `550` for `Advanced Science Tech`) | `501.4` rep (`42/145` nodes unlocked).
- **Roster (`9` Kerbals):**
  - **At KSC (`5` Available):** `Jeb` (Pilot), `Val` (Pilot), `Bill` (Engineer), `Bob` (Scientist), `Sivey` (Scientist).
  - **On `Hestia 1` (`4` Assigned):** `Munbro` (Pilot, `PPD-12 Cupola`), `Lagergee` (Engineer, `PPD-F412M`), `Leested` + `Jouki` (`2/2` Scientists in `PMA-4 'Nature'` lab).
- **Active contracts (`6`):**
  - `CrewMun` (`Explore The Mun (Crew)` — `Land` + `Return Home` remaining for `Artemis 2`).
  - `MoonLanding-Crew` (`First Crewed Landing on The Mun` — `+$90k` rew, stacked with `Artemis 2`).
  - `DeployedScienceContract` (Mun `Go-ob ED Monitor` — `+$162.5k` rew, stacked with `Artemis 2`).
  - `RoverConstructionContract` (`Contract Rover 2b` at `-12.99° S, +143.04° E` -> `Zone 9F34-S` `1.9 km`, `+$312.5k` rew — stacked with `Artemis 2`; pack `3× RoveMax Model M1` + battery + `2× OX-STAT` for Bill).
  - `MoonRover` (`Robotic Rover on The Mun` — `Alpha` at `-7.13° S, +128.41° E`, `+$60k` rew, for `Selene 6`).
  - `SCAN_Trivial.Mun.ResourceLoRes` (`+$108k` rew — `M700` scanning passively on `Iris-Mun Mapper`).
- **High-value offered contracts (for rebuilding cash):**
  - `MoonRover` (`Robotic Rover on The Mun (uncrewed)`): `$60k` adv + `$60k` rew = `$120k`.
  - `MinmusRover` (`Robotic Rover on Minmus (uncrewed)`): `$75k` adv + `$75k` rew = `$150k`.
  - `RecoverAsset` (`Save Milmal Kerman`, Mun): `$70k` adv + `$160k` rew = `$230k` (+ free Kerbal).
  - `FlybyEve`: `$150k` adv + `$150k` rew = `$300k` (cheap uncrewed probe).
  - `MinmusOrbit` (`First Crewed Orbit of Minmus`): `$90k` adv + `$90k` rew = `$180k`.
  - `DeployedScienceContract`: `$94k` adv + `$244k` rew = `$338k`, and `$62.5k` adv + `$162.5k` rew = `$225k` (stackable with `Artemis 2`).
  - `StationContract`: `$70k` adv + `$192k` rew = `$262k`, and `$33k` adv + `$90k` rew = `$123k`.
  - `SurveyContract`: `$181k` adv + `$369k` rew = `$550k`.
- **In Orbit (Equatorial LKO):**
  - **`Hestia 1`** (`~95 t`, `150.9 × 145.7 km`, `0.1°`): Full LKO Space Station, Lunar Propellant Depot, & `FreeIVA` Hydroponics/Centrifuge Wing:
    - **Crew:** `Munbro`, `Lagergee`, `Leested`, `Jouki` + parked `3`-seat `Mk1-3` lifeboat (`Poodle` safed) + `Pollux 1` tug (`Terrier` safed).
    - **Modules:** Core (`PMA-2`, `PMA-4` Lab, `PMA-3`, `PMA-MULT`, `SCATTER-1`) + `Hestia Refit 1` + `Hestia Depot 1` (`Jumbo-64` orange tank, `~3,600` LF) + `Hestia Hab 1` (`100% FreeIVA`: `PPD-F412M` greenhouse + `6× OX-10L` solar + **`PPF-C 'Coriolis'` inflated & spinning at `0.51 g`** + `PMA-MULT` hub + `2× PAS-G 'G4RD3N'` + `3` extra ports).
    - **Life support:** `Snacks = 869/3,400`, `Soil = 600/600` (converting backlog). Both `PPD-F412M` and `PPF-C 'Coriolis'` `SoilRecycler`s are now **ON** (`7.2` net Snacks/day -> `~140–154` days autonomy).
- **In Orbit (Mun):**
  - **`Iris-Mun 1/2/3`** (`800.0 × 799.9 km`, `0.8°`, `6.84 h`, `119.9° / 117.8° / 122.3°` spacing): `2G` `RA-2` equilateral relay constellation providing 24/7 farside Mun coverage.
  - **`Iris-Mun Mapper`** (`100.0 × 99.9 km`, `86.1°` polar, `429 m/s` rem): `M700` (`ResourceLoRes`, `DisableStockResource = True`), `SCAN-R` (`ResourceHiRes` done), and `VS-1` (`VisualHiRes`) scanning passively.
- **Completed (all archived & committed):** `Castor 0–8`, `Pollux 1`, `Hestia 1`, `Hestia Crew 1`, `Hestia Exp 1–3`, `Hestia Refit 1`, `Hestia Depot 1`, `Pollux Tug Depot`, `Artemis 1`, `Hestia Hab 1`, `Athena 1` Pad Systems & LES Test, `Iris-Mun`.
- **Proven craft templates:**
  - **`Athena 1` / `Hestia Expedition 3.craft` (`4`-seat `Mk3B 'Pandora'` CSM on `KL-250 M`):** `81.98 t` pad, `4,843 m/s` vac (`LES` in Stage 3 with `Poodle` + booster sep -> `22.59 t`, `1.13` vac TWR, `2,600 m/s` CSM, `1,006 m/s` remaining in `150 km` LKO), `140` MP (`60` pod + `80` `FL-T6000`), built-in `0.8 kN` pod RCS, `2× OX-10L`, `2× FuelCell`, `DTS-M1`, `2× ScienceBox`, `probeCoreOcto2`, tucked `2×` drogues + `4×` mains (`4.5 m/s` touchdown).
  - **`Hestia Hab 1.craft` (`KL-250 Heavy` w/ `4× Sepratron I`):** `215 t` pad, `4,342 m/s` vac, clean `Sepratron I` side-core sep.

## Operational Conventions & Known Issues
- **`fsw/payload.py` open-bay order (unfixed, polish next session if desired):** `deploy_solar_and_antennas()` calls `mj.utilities.solar_panels.extend_all()` *before* setting `bay.open = True`, so stowed `OX-10L` panels inside `FL-T6000` must be extended manually unless `fsw/payload.py` is updated to open bays first + wait + trigger `v.parts.solar_panels` directly.
- **Station rendezvous floor (`>= 150 m`):** Always use `distance_m >= 150.0` at `Hestia 1` (stays inside KSP's `200 m` docking-port targeting range while clear of station modules).
- **Manual undocking at stations:** Always use `wait_for_player` checkpoints around `Hestia 1` (never `craft.undock()`). On returning CSMs after docking, include direct `Decoupler.2` fallback in `deorbit` in case KSP renumbers stages.
- **Manual rover driving:** `ParallaxContinued` has `collisionLevel = 2` (physical rock colliders); land via MechJeb near `Site Alpha` and drive manually.
- **Contract rules:** Keep return ships undocked (`30 m` EVA station-keep) before `ReturnHome` to protect `NewVessel` GUIDs; for `CrewMun` + `MoonLanding-Crew`, the same `>= 2`-crew vessel that lands must return (`Athena` CSM + detachable wide `2.5 m` Descent Stage).

## Next Tasks (see `ROADMAP.md`)
1. **`Selene 6` (`MoonRover`, uncrewed)** — `RoveMate` + `RoveMax M1` wheels + skycrane/lander (`Alpha -7.13° S, +128.41° E -> Beta -> Charlie`, manual driving). Also clears `550` sci for `Advanced Science Tech`.
2. **`Artemis 2` (`CrewMun` + `MoonLanding-Crew` + Mun `DeployedScience` + `RoverConstructionContract`)** — `4`-seat `Athena` (`Pandora`) CSM + detachable wide `2.5 m` Mun Descent Stage (`Kelus-LV` ladders + `4× LTR-2` outriggers + cargo container with `Go-ob ED` kit & `3× RoveMax M1` + battery + `2× OX-STAT` for `Contract Rover 2b` at `-12.99° S, +143.04° E`) on `KL-250 Heavy`, crewed by the OG 4 (`Jeb`, `Val`, `Bill`, `Bob`).
3. **Future `Orion` Minmus ISRU goal:** Unlock `Advanced Science Tech` (`550` sci — `Drill-O-Matic Jr.` + `Convert-O-Tron 125`; `542.1` sci in hand) to pair with `PPD-F412M` (`Ore -> Snacks`) for net-positive infinite food & fuel.
