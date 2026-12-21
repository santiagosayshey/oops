<p align="center">
  <img src="assets/oops_flag.png" alt="OOPS Agency Flag" width="380" />
</p>

<h1 align="center">OOPS — Orbital Operations & Propulsion Systems</h1>

<p align="center">
  <em>"A serious attempt at unseriousness."</em>
</p>

---

**OOPS** is a hardcore Kerbal Space Program career save (**no reverts, no quicksave reloads, CommNet required, plasma blackout enabled**) driven by git-tracked Python flight software, a real-time web Mission Control cockpit, an offline 3D Craft Studio & wind-tunnel auditor, and a standardized zero-debris fleet.

Every hull loss and crew fatality is permanent. Vehicles prove themselves on uncrewed flight tests (`FT-1` / `FT-2`) before Kerbals strap in.

## Flight Software Philosophy

> **MechJeb flies, kRPC reads/triggers, Missions decide.**

- **`fsw/`** — Thin, unit-tested Python wrappers around MechJeb (ascent, maneuvers, rendezvous, landing, aircraft/spaceplane guidance), kRPC telemetry, Trajectories deorbit targeting, SCANsat, science collection, and lossless WebP photo ops.
- **`missions/`** — Short, linear mission scripts (`~100–250` LOC) calling `craft.require(craft.<op>())`. Completed flights are archived in `missions/archive/`.
- **`mc/`** — **Mission Control V5** (`http://127.0.0.1:8765`): live telemetry cockpit, mission runner with semantic event logs (`SAFE` / `PROMPT` / `ABORT`), flight replay (`/flights`), and **Craft Studio** (`/studio`) for offline 3D blueprint & aerodynamics audits.
- **`tools/`** — Offline `.craft` Δv/TWR/staging auditor (`inspect_craft.py`), unlocked part catalog (`parts.py`), AST linter (`lint.py`), kRPC API lookup (`krpc_api.py`), and save/live status (`status.py`).
- **`mods/`** — Custom KSP part & patch mods (`OOPS_Parts/`, `OOPS_Patches/`).

## Active Fleet

Full specs, subassembly constraints, and calibrated flight constants live in [docs/reference/fleet.md](docs/reference/fleet.md).

| Vehicle | Class | Capability | Notes |
|---|---|---:|---|
| **Hyperion 1** | `1.875 m` LV | `4.0 t` LKO | Zero-debris smart S2 |
| **Atlas 1** | `2.5 m` LV | `6.0 t` LKO | High-energy lunar/interplanetary upper (`~2,300 m/s` spare) |
| **Atlas 2** | `2.5 m` LV | `27.0 t` LKO | Crew-rated (`Allosaur` + `Iguanodon`) |
| **Kronos 1** | `3.75 m` LV | `57.0 t` LKO | Heavy lifter (`Manatee` + `Vulture`) |
| **Titan 1** | `5.0 m` LV | `150.0 t` LKO | Super-heavy with recoverable `7× Vesuvius` S2 |
| **Athena 3** | Crewed CSM | 3-crew LKO/Lunar | `Pavonis` hydrolox CSM (`~2,450 m/s`), dual `ScienceBox`, `RC.stack` |
| **Phoebe 3** | Lunar Lander | 2-stage LOR | `3,917 m/s` expendable Mun/Minmus lander |
| **Helios 1** | Mk2 SSTO | 6-seat Crew | Runway-to-`Hestia 1` crew rotation orbiter |
| **Helios 2** | Mk4 SSTO | `40+ t` Cargo | `15 m` dual cargo bay, `$10.3k` net LKO round-trip to Runway 09 |

## Quick Commands

```bash
make mc                                         # Launch Mission Control V5 & Craft Studio (:8765)
.venv/bin/python tools/lint.py                  # AST & FSW contract lint (must pass 0/0)
.venv/bin/python -m unittest discover -s tests  # Run FSW & tool unit tests
.venv/bin/python tools/inspect_craft.py "<Name>" # Audit VAB .craft staging, TWR, and Δv
.venv/bin/python tools/studio_server.py --inspect-craft "SPH/<Name>" # Audit SPH aero & gear
```

## Commit Convention

Commits follow **Conventional Commits** (`subject <= 72` chars):

- `feat(scope):` / `fix(scope):` / `refactor(scope):` — Flight software (`fsw/`), tools, and mods
- `mission(<program>):` — Mission archives, debriefs, and calibrated flight constants
- `mc(scope):` — Mission Control V5 & Craft Studio frontend/backend
- `docs(scope):` / `chore(scope):` — Documentation, handoffs, and workspace maintenance
