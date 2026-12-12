---
name: ksp-reference
description: >-
  Use when designing KSP rockets, checking KL-* booster subassemblies, naming programs,
  or working with KSP/kRPC 0.8.0/MechJeb technical gotchas in the OOPS career save.
---

# OOPS KSP & kRPC Reference

## Mod Stack & Save Settings
- **Automation:** `kRPC 0.8.0` (`KRPC.MechJeb`, `KRPC.ScanSat`, `KRPC.KerbalEngineerRedux`) + `MechJeb2 2.15.4.0` + `MechJebUnlocked` (all modules unlocked from start).
- **Mods:** `CommunityTechTree`, `ProbesBeforeCrew`, `ContractConfigurator` + `CareerEvolution`, `ReStock` + `ReStockPlus`, `NearFuture*`, `FarFutureTechnologies`, `CryoEngines`, `SCANsat`, `Snacks`, `KerbalEngineerRedux`, `OuterPlanetsMod`, `MinorPlanetsExpansion`.
- **Hardcore settings:** No Reverts, `enableGroundStations = False` (KSC L2 50G only), `requireSignalForControl = True`, `plasmaBlackout = True`.
- **CommNet / Mapping:** `Iris 1–6` provide Kerbin/Mun/Minmus relay coverage (`50M` direct `D-50` or `HG-20`/`DTS-M1` reaches Minmus); `Selene 3A` and `Boreas 2B` provide Mun/Minmus polar relays and SCANsat maps. Use `tools/status.py` or `persistent.sfs` for live vessel details.

## Program Naming & Standardized Boosters (`KL-*`)
- **Programs:** `Icarus` (uncrewed Kerbin), `Argus` (observation/SCANsat mappers), `Iris` (CommNet relays), `Cadmus` (constellation carriers deploying `Iris` + `Argus`), `Selene` (uncrewed Mun), `Boreas` (uncrewed Minmus), `Castor` (crewed Kerbin Mercury/Gemini), `Pollux` (uncrewed LKO docking target/tug), `Hestia` (orbital space stations), `Artemis` (crewed Mun), `Orion` (crewed Minmus), `Hermes` (rescue/recovery), **`<Craft> FT-#`** (uncrewed flight/qualification tests, e.g. `Athena FT-1`, `Orion FT-1`).
- **Subassembly rules:** Top interface decoupler is root (`TD-12` / `TD-25`); wet adapters belong to the lower booster; stacked core tanks use bottom-up fuel flow priority (`0, -1, -2...`).
- **Zero-debris Gen-2 booster rule (mandatory):** Never abandon spent booster stages in stable orbit. Gen-2 boosters (`Hyperion 1`, `Atlas 1`, `Kronos 1`) own **100% of Pad → circular LKO** (payload stays 100% full); Stage 1 drops suborbitally, and smart Stage 2 (`OKTO2` + RW + `16-S` + `SP-W 3x2` + RCS) **always self-deorbits** after payload release.
- **Gen-2 Pure-Inline Boosters (zero SRBs, fairing-root, smart Stage 2, subassemblies):**
  - **`Hyperion 1 Booster`** (`1.875 m`, `32` parts, ~`5 t` proven to LKO, `~$18k`): `AE-FF1.5` (Root, `Staging Disabled`) + S2 `Service Bay (1.875m)` (`OKTO2` + `15 kNm` RW + `Z-1k` + `45` MP + `4×` 5-way aero RCS + `16-S` + `2× SP-W 3x2`) + `FL-TX900` (`LCH4/Ox`) + `EP-18` + `MU-10 'Buzzard'` (`90 kN`, `375 s`) | S1 `2× FL-TX1800` (`LCH4/Ox`, `prio 0/1`) + `EP-18` (`Staging Disabled`, 5-node) + `5× MR-1 'Compsognathus'` (`425 kN`, `325/335 s`) + `4× AV-R8` (no roll) + `2×` clamps. (`27.48 t` pad @ `2.37 t`, `1.53` SL TWR, `4,385 m/s` vac; `Argus 4` reached `230 km @ 84°` polar with `526 m/s` left in S2.)
  - **`Atlas 1 Booster`** (`2.5 m`, `35` parts, ~`25 t` to LKO, `~$52k`): `AE-FF2` (Root, `Staging Disabled`) + S2 `FL-T6000`/`X200-32`/`X200-16` (`LCH4/Ox`, `prio 0/1/2`, `OKTO2` + `10 kNm` RW + `8×` RCS + `2× DTS-M1` + `2× SP-W 3x2`) + `EP-25` + `Harrier` (`376 s`, `4×` `12°` verniers) | S1 `2× Jumbo-64` (`LCH4/Ox`, `prio 0/1`) + `Allosaur` (`1,850 kN`, `330/345 s`, **`gimbalResponseSpeed = 2` -> trim gimbal to `35%`**) + `4× Delta-Deluxe` (**`Authority Limiter = +10°`, no roll**) + `4×` clamps. (`98.55 t` pad on `Vigilance 1`: `Inc 0.1°` rock-solid ascent, `3,300 m/s` left in `100 km` LKO — dual-use carrier straight to Minmus/Duna/Eve!)
  - **`Kronos 1 Booster`** (`3.75 m`, `31` parts, ~`70 t` proven to LKO): `AE-FF3` (Root, `Staging Disabled`) + S2 `FL-T9000`/`S3-7200`/`S3-3600` (`LCH4/Ox`, `prio 0/1/2`, `OKTO2` + `10 kNm` RW + `8×` RCS + `2× 16-S` + `2× SP-W 3x2`) + `EP-37` + `Vulture` (`1,000 kN`, `386 s`) | S1 `2× S3-14400` (`LF/Ox`, `prio 0/1`) + `Manatee` (`4,500 kN`, `285/315 s`) + `4×` clamps, finless. (`301.8 t` pad @ `63.3 t`, `1.38` SL TWR, `3,709 m/s` vac; `Artemis 2` reached `100 km` LKO with `309 m/s` left, `Hermes 2` with `510 m/s` left.)
- **Legacy Gen-1 Boosters (`KL-*`):**
  - **`KL-125L`** (~2.5 t to 100 km LKO): `TD-12` + `3x FL-T400` + `Swivel` + `2x Hammer @ 75%`.
  - **`KL-125M`** (~5–6 t to LKO): `TD-12` + `4x FL-T400` + `Swivel` + `3x Thumper @ 80%`.
  - **`KL-187M`** (~9–11 t to LKO): `TD-12` + `FL-A151L` + `3x FL-TX900` + `Bobcat` + `2x Thumper @ 75%`.
  - **`KL-250M`** (~17–22 t to LKO): `Jumbo-64` + `Mainsail @ 75%` + `2x Thumper @ 75%`.
  - **`KL-250H`** (~25–30 t to LKO): `Jumbo-64` + `X200-16` + `Mainsail @ 90%` + `4x Thumper @ 85%`.
  - **`KL-250SH`** (~45–55 t to LKO): `3x Mainsail` + `3x Jumbo-64` + `3x X200-32` + `4x Sepratron I` asparagus triple-core.

## Verified Technical Facts
1. **kRPC `0.8.0` API names:** `krpc.Connection`, `conn.krpc.game_scene`, `krpc.error.RemoteError`; parachutes use `chute.arm()` / `chute.armed`; part modules use `action_list` (`act.activated = True`), `event_list` (`ev.trigger()`), `field_list` (`fld.value`).
2. **Experiment Return Unit (`ModuleScienceContainer`):** `CollectAllEvent` stays inactive when the PAW is closed. Trigger `CollectAllAction` via `mod.action_list` instead.
3. **`plasmaBlackout = True`:** Kills MechJeb Smart A.S.S. in plasma. Before separating the service stage (while comms are live), turn Smart A.S.S. off, enable stock SAS Retrograde, retract whip antennas, then stage.
4. **MechJeb Classic Ascent polar bug:** Coasting past the pole causes Classic Ascent's built-in circularizer to plan a retrograde burn. Keep `skip_circularization = True` and circularize via MechJeb Maneuver Planner (`circularize`).
5. **HeatShields:** `HeatShield1` appears in `vessel.parts.decouplers` with `stage = -1`. Never auto-decouple it.
6. **Δv & KER:** `vessel.dry_mass` excludes all resources (including Heat Shield Ablator). Always query KER (`conn.kerbal_engineer_redux.stages(vessel)`).
7. **Contract vessel types:** `Probe` contracts require the vessel to launch without relay antennas (or be renamed to `Probe` in KSP UI); mutating `vessel.type` via kRPC does not trigger Contract Configurator events.
8. **Part catalog (`tools/parts.py`):** Always filter out `category = none` / `TechHidden = True` entries from `ModuleManager.ConfigCache` (ReStockPlus hidden Making History clones).
9. **Rocket design:** `LV-303 'Pug'` has `0°` gimbal (avoid on asymmetric landers; use `LV-909 'Terrier'`). `Probodobodyne RND` has no reaction wheel. Disable fairing staging in VAB when `ascent.py` jettisons fairings directly, and always mount fairing bases **above** the core/booster decoupler (or pass `fairing_alt_km` below core burnout altitude).
10. **Elliptical plane changes & LKO phasing:** Never use `eq_nearest_ad` on inclined Mun/Minmus returns — capture `Ap <= 6,000 km` at Pe first, then use `eq_highest_ad`. For `Hestia 1` (`150 km`) returns, capture into `120 km` LKO so MechJeb Rendezvous Autopilot (default 5-orbit phasing cap) phases cheaply instead of climbing to `268 km`.
11. **ParallaxContinued & Breaking Ground:** `ParallaxContinued` has `collisionLevel = 2` (solid boulders; toggle `Ctrl + P` -> `Highlight Collideable Objects` live). Use `~1:1` squat wide landers (`Hermes 2` Athena) with a `150 m` radar hover option and a nose `Clamp-O-Tron`. Deploy Breaking Ground units via standard inventory tiles (dropping them in `I` mode locks them as un-grabbable 1-part vessels).
12. **Zero-debris tug impact separation & focus retention:** After burning retrograde to `Pe -5 km` on a disposable transfer stage/tug, align `normal_plus` before decoupling so the payload separates sideways clear of the forward-drifting stage. **Switch `vessel.parts.controlling` to a part on the retained payload BEFORE firing the decoupler** (KSP keeps focus on whichever sub-vessel owns the active controlling part). Keep child control-point selection + `craft.activate_engines()` outside carrier-conditional branches.
13. **Mun-safe Minmus & multi-moon transfers:** MechJeb `operation_transfer` ignores intermediate bodies, so `0°` equatorial Minmus transfers can clip Mun SOI. `fsw.transfer_to_body()` (`avoid_obstruction=True`, default) inspects `nodes[0].orbit.next_orbit` before burning and automatically clears + warps `>= 2 h` if a sibling moon (`Mun`) obstructs the path (`0 m/s` penalty). Use `craft.match_planes("Minmus")` (`OperationPlane` at `rel_highest_ad`) when a co-planar transfer is desired.
14. **Actuator phase-lag wobble (`Allosaur`):** `Allosaur` has `gimbalResponseSpeed = 2` (`6×` slower than `Harrier`'s `12`), causing navball limit-cycle hunting at `100%` gimbal. Trim `Allosaur` gimbal to `35%` and keep `4× Delta-Deluxe Winglets` Pitch/Yaw active at `+10°` (`authorityLimiter ≈ 40`, `actuatorSpeed = 25`, `Roll = Disabled`).
