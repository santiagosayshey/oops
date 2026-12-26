---
name: ksp-reference
description: >-
  Use when designing KSP rockets, naming programs, or working with KSP/kRPC 0.8.0/MechJeb
  technical gotchas in the OOPS career save.
---

# OOPS KSP & kRPC Reference

- **Active LV & Spacecraft Specs:** [docs/reference/fleet.md](file:///home/schau/code/ksp/docs/reference/fleet.md)
- **Planetary & Orbital Constants:** [fsw/bodies.py](file:///home/schau/code/ksp/fsw/bodies.py)

## Save Settings, CommNet & Naming
- **Automation & Mods:** `kRPC 0.8.0` (`KRPC.MechJeb`, `KRPC.ScanSat`, `KRPC.KerbalEngineerRedux`), `MechJeb2 2.15.4.0` + `MechJebUnlocked`, `CTT`, `ProbesBeforeCrew`, `CareerEvolution`, `ReStock/Plus`, `NearFuture*`, `FarFutureTechnologies`, `CryoEngines`, `SCANsat`, `Snacks`, `KER`, `OPM`, `MPE`.
- **Hardcore settings:** No Reverts, `enableGroundStations = False` (KSC L3 `250G` DSN only), `requireSignalForControl = True`, `plasmaBlackout = True`.
- **CommNet / Mapping:**
  - Deep-space & planetary relays: **`Iris-Deep`** (`3× 169.4G` Kerbin ring), **`Iris-Duna`** (`3× 100G` Duna `5,000 km` ring), **`Iris-Mun`**, **`Iris-Minmus`**, and **`Argus Duna`** (`320 km` Ike polar mapper/relay).
  - Local Kerbin/Mun/Minmus: `Iris 1–6` (`50M` direct `D-50`/`HG-20`/`DTS-M1` reaches Minmus); **`Selene 3 Relay`** and **`Boreas 2 Relay`** provide Mun/Minmus polar relays and SCANsat maps. Use `tools/status.py` for live vessels.
- **Vehicle vs. Mission Naming:** Name vehicles by airframe/class + block (`Daedalus 1`, `Athena 3`, `Phoebe 3`, `Titan 1`); increment only on a new airframe/block. Name mission scripts by sortie (`d1_island_rtb.py`, `orion_3.py`).
- **Programs:** `Icarus` (uncrewed Kerbin), `Daedalus` (aircraft), `Helios` (orbital SSTOs), `Argus` (SCANsat/observation), `Iris` (CommNet relays), `Cadmus` (constellation carriers), `Selene` (uncrewed Mun), `Boreas` (uncrewed Minmus), `Castor` (Mercury/Gemini), `Pollux` (LKO targets/tugs), `Hestia` (stations), `Artemis` (crewed Mun), `Orion` (crewed Minmus), `Hermes` (rescue/tanker/recovery), `Sisyphus` (asteroids/ISRU), `Ares` (uncrewed Duna), `Aphrodite` (uncrewed Eve), `Odyssey` (crewed interplanetary), `<Craft> FT-#` (flight tests).
- **Crewed Classes:** `Athena` (CSM), `Phoebe` (2-stage lunar lander), `Persephone` (single-stage planetary lander), `Odysseus` (nuclear mothership).
- **Zero-Debris Gen-2 Rule:** Never abandon spent boosters in stable orbit. `Hyperion 1`, `Atlas 1`, `Atlas 2`, `Kronos 1`, and `Titan 1` own 100% of Pad -> LKO; S1 drops suborbitally and smart S2 self-deorbits after stable-orbit payload release.

## kRPC & MechJeb Gotchas
- **kRPC `0.8.0` API:** `krpc.Connection`, `conn.krpc.game_scene`, `krpc.error.RemoteError`; chutes use `chute.arm()` / `chute.armed`; modules use `action_list` (`act.activated = True`), `event_list` (`ev.trigger()`), `field_list` (`fld.value`).
- **Unloaded vessels report `0` resources:** `vessel.resources.amount(...)` returns `0` outside `2.5 km`. Use `tools/status.py --vessel "<name>"` (offline `.sfs`) for unloaded stations.
- **Δv & KER:** `vessel.dry_mass` excludes Ablator and other resources — always use KER (`craft.stage_dv_ms`) or `tools/inspect_craft.py`.
- **`ScienceBox` (`ModuleScienceContainer`):** `CollectAllEvent` is inactive with PAW closed; trigger `CollectAllAction` via `mod.action_list`.
- **Contract vessel types:** `Probe` contracts require launching without relay antennas (or renaming in KSP UI); mutating `vessel.type` via kRPC does not trigger Contract Configurator.
- **Classic Ascent polar bug:** Built-in circularizer plans retrograde after crossing the pole — keep `skip_circularization = True` and circularize via Maneuver Planner (`circularize`).
- **Elliptical plane changes & phasing:** On inclined Mun/Minmus returns, capture `Ap <= 6,000 km` first and plane-change at `eq_highest_ad` (never `eq_nearest_ad`). Capture `Hestia 1` (`150 km`) returns into `120 km` LKO so 5-orbit Rendezvous phasing stays cheap.
- **Sibling-moon transfer obstruction:** `OperationTransfer` ignores intermediate moons; `transfer_to_body(..., avoid_obstruction=True)` checks `next_orbit` and auto-warps `>= 2 h` to clear Mun photobombs.
- **Asteroids & solar-orbit quirks (`Sisyphus 1`):** `sc.vessels` omits unvisited `SpaceObject` asteroids (read `sc.target_vessel`). Check target-SOI inclination/Pe before launch (raise Ap at AN/DN before plane changes). At `< 1°` solar phase angle, `OperationLambert` can pick `> 10 km/s` backward branches and `Rendezvous Autopilot` drops into close-range mode at `~88 Mm`. From high Kerbin capture ellipses (`Ap > target_moon_alt`), shape Ap directly instead of circularizing at Pe.
- **Waterfall `bounding_box()` trap & `Fuji` gimbal (`Prometheus 1 FT-1`):** `ModuleWaterfallFX` invisible plume meshes (`MainPlume` `fx-cylinder`) inflate `vessel.bounding_box()` even at `0%` throttle (`+38.0 m` below `cryoengine-fuji-1`) — exclude `ModuleWaterfallFX` parts when computing foot/ground clearances; use `35%` `Fuji` gimbal on lightweight `2.5 m` cores vs `100%` on heavy `5 m` boosters.

## Rocket Design & Staging
- **Sustainer TWR hard rule:** Any S2 igniting with `< 2,400 m/s` accumulated ascent Δv requires `Vac TWR >= 0.85` (`tools/inspect_craft.py` blocker).
- **Actuator wobble (`Allosaur`, `Fuji`):** `gimbalResponseSpeed = 2` causes limit-cycle hunting at `100%` gimbal — trim gimbal to `35%` and keep `4× Delta-Deluxe` winglets at `+10°` (roll disabled).
- **Part traps:** `LV-303 'Pug'` has `0°` gimbal (use `Terrier` on asymmetric landers). `Probodobodyne RND` has no RW. `ScienceBox` is adapter-shaped (`0.625 m` top -> `1.25 m` bottom). `HeatShield1` shows up in `vessel.parts.decouplers` with `stage = -1` (never auto-decouple).
- **Fairings, LES & VAB Compass:** **Never enable fairing staging in VAB and never put fairings in VAB staging checklists** (`ascent.py` calls `f.jettison()` directly on all unjettisoned fairings at `55 km`); mount fairing bases above booster decouplers. `LaunchEscapeSystem` has no staging-disable toggle — park it at Stage 0/1 above the SM decoupler and bind the Abort group (`LES + pod decoupler + welded fairing + booster shutdown`); `ascent.py` drops it at `les_alt_km = 60.0` km (**gotcha:** decoupling Stage 0 LES collapses the empty stage and decrements `vessel.control.current_stage` by `1` without staging S1 — verify active engine counts, not just `Stage N`). **VAB compass:** `VAB X = ±` sits North/South (perpendicular to an equatorial `090°` gravity turn — mount 2× side SRBs here); `VAB Z = ±` sits East/West (in the pitch-over plane).
- **Engine Plates (`EP-18/25/37/50`):** Top->engine nodes crossfeed; bottom decoupler node has `crossfeed = 0` with no PAW toggle. Use an `FTX-2` fuel duct to drain upper tanks across an Engine Plate.
- **Separation & focus:** Always decouple controllable S2/tugs in a stable orbit at `wait_for_player`. For in-script single-craft drops, switch `vessel.parts.controlling` to the retained craft *before* decoupling and keep child control-point + `craft.activate_engines()` outside carrier guards.
- **Part catalog (`tools/parts.py`):** Filter out `category = none` / `TechHidden = True` (hidden ReStockPlus Making History clones).

## Atmosphere & Reentry
- **`plasmaBlackout = True`:** Kills Smart A.S.S. in plasma. Before SM drop (while comms are live), turn Smart A.S.S. off, enable stock SAS Retrograde, retract whip antennas, then stage.
- **Off-Kerbin entry & ascent (`Ares 1`):** Never arm Duna RealChutes while supersonic (`~900 m/s` at `25–30 km`) — wait until `< 450 m/s` (or retro-brake) first. Never enable MechJeb `auto_deploy_antennas = True` on off-Kerbin uncrewed ascents (it retracts dishes on liftoff, killing CommNet).
- **Duna powered + chute landing (`Ares 3`):** MechJeb `land_at_target` diverges on Duna's thin-atmosphere course corrections — use `targeted=False` (`land_somewhere()`) with pendulum-stable chutes mounted above landing CoM (`arm_parachutes` `< 12 km` & `< 450 m/s`), and keep Duna chutes out of intermediate ascent stages (or rely on `mustGoDown=True`).
- **Calibrated KSC `deorbit_to_ksc` `sm_sep_bias_deg` (`Pe 24 km` capsule default, `target_lon -66.0°`, SM sep @ `95 km`):** `Athena 2` (heavy LFO SM) = **`22.0°`**; **`Athena 3`** = **`2.0°`** (dry lunar Hydrolox SM) / **`8.0°`** (full-fuel LKO Hydrolox SM, calibrated on `Athena 3 FT-1`). Always pass `collect_science=False` to `reenter_and_land()` on multi-`ScienceBox` crewed craft.
- **High-energy retrograde crewed entry (`Helios 2 M1`):** Retrograde return adds Kerbin's `+175 m/s` rotation (`~3.39 km/s` surface); target **`Pe 36–38 km`** (not `32 km`) to prevent 1-star Engineer/Scientist G-LOC, and keep an `RC-001S` backup core on solo non-Pilot pods.
- **RealChute drogue pre-arm trap (`Helios 2 M1`):** Never pre-arm an `RC.stack` / `30 km`-trigger drogue above plasma (`phases.reenter` at `120 km`) — it deploys at `30 km` / `2.4 km/s` (`24.8 g` snap + instant burn-off, dumping terminal-velocity shock onto the main chute). Gate drogues with `minPressure` / `<= 8–10 km` pre-deploy or arm below plasma (`< 15 km`, `< 450 m/s`).

## Snacks & Local Mods
- **`Snacks v1.29.0` (IL-verified):** Nominal rate is `0.60` net Snacks/Kerbal-day recycled (`3.0` raw; `snacksPerMeal = 1`, `mealsPerDay = 3`, `recyclerEfficiency2 = 80`, `canStarveToDeath = False`; SSPXr `SoilRecycler` scales throughput with `ScienceSkill`, stock uses `ConverterSkill`). Keep **`Consume E.C. in background` (`backroundECUsage`) = `False`**. **Warp-drop bug (`SnacksUtils.dll`):** stale uncrewed `VESSEL_TIMER` (`Artemis 2`) pins catch-up to `577.46 s`/step (`~50` real s/meal), and `FixedUpdate` jumps `cycleStartTime = UT` before the coroutine finishes while `OnSave` drops the backlog — so any scene change discards `~99.7%` of warped meals (still size future crewed interplanetary tanks for nominal consumption). **EVA post-warp rule:** never warp on EVA, and bounce to Space Center/Tracking Station before EVA after any `> 5`-day warp.
- **`ParallaxContinued` & Breaking Ground:** `collisionLevel = 3` (large solid boulders; `Ctrl + P` -> `Highlight Collideable Objects`). Favor `~1:1` squat landers with nose ports. Deploy Breaking Ground units from inventory tiles (never drop via `I` mode).
- **`RealChute` UI & symmetry bug:** Right-click chute -> `Show Parachute Editor` -> select preset -> confirm -> `Apply to all symmetry counterparts`. **Known bug:** `Apply to all symmetry counterparts` copies `deployOnGround` to `ProceduralChute` but can leave `RealChuteModule.deployOnGround = False` on the counterpart — click `Apply Settings` directly on each symmetry chute (or verify both `RealChuteModule` blocks in `.craft`) before flying.
