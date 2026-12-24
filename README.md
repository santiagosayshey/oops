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

## Career Highlight Reel

Browse all 30 curated mission, orbital, surface, spaceplane, and custom-hardware frames from the career save in **[HIGHLIGHTS.md](HIGHLIGHTS.md)**.

<table>
  <tr>
    <td width="50%">
      <a href="HIGHLIGHTS.md#2-hestia-1-space-station--zero-debris-logistics">
        <img src="docs/highlights/06_hestia_1_station_complete.webp" alt="Hestia 1 Space Station with Athena 2 docked in 150 km LKO" />
      </a>
      <br />
      <sub><strong>Hestia 1 Space Station</strong> — 150 km LKO complex with <code>Coriolis</code> centrifuge, science lab, depot, and docked <code>Athena 2</code> on Expedition 5.</sub>
    </td>
    <td width="50%">
      <a href="HIGHLIGHTS.md#4-orion--artemis-3--apollo-style-lor--hopper-campaigns">
        <img src="docs/highlights/16_orion_3_minmus_grand_tour.webp" alt="Orion 3 crew with Phoebe 3 on Minmus Flats during the 9/9 Grand Tour" />
      </a>
      <br />
      <sub><strong>Orion 3 Minmus Grand Tour</strong> — 346 km across 7 autonomous ZEM/ZEV ballistic hops closing 9/9 Minmus biomes (124/124 experiments).</sub>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <a href="HIGHLIGHTS.md#5-ares-duna-program--sisyphus-asteroid-capture">
        <img src="docs/highlights/18_ares_1_duna_low_orbit.webp" alt="Ares 1 orbiter and lander stack in low Duna orbit" />
      </a>
      <br />
      <sub><strong>Ares 1 at Duna</strong> — Low Duna orbit prior to its dust-storm landing and 25-experiment telemetry return (+587.3 net science).</sub>
    </td>
    <td width="50%">
      <a href="HIGHLIGHTS.md#7-atmospheric-aviation--ssto-spaceplanes--daedalus--helios">
        <img src="docs/highlights/27_helios_2_hypersonic_ascent.webp" alt="Helios 2 heavy cargo SSTO climbing hypersonically into orbit" />
      </a>
      <br />
      <sub><strong>Helios 2 Cargo SSTO</strong> — 214 t Mk4 heavy spaceplane (40+ t LKO cargo) climbing on <code>4× C.U.T.L.A.S.S.</code> engines; $10.3k net orbital round-trip.</sub>
    </td>
  </tr>
</table>

## Mission Control V5 & Craft Studio

`make mc` launches the unified **FastAPI + SvelteKit** web application on `http://127.0.0.1:8765`, combining three monochrome dark-mode workspaces:

- **Live Cockpit (`/`)** — Real-time kRPC orbital/surface telemetry, multi-tab mission runner with semantic log badges (`SAFE` / `PROMPT` / `ABORT`), live maneuver & warp status, career economy/contract tracker, and an embedded CapCom terminal.
- **Craft Studio (`/studio`)** — Offline 3D `.mu` vehicle viewer and five-body wind-tunnel auditor inspecting center of mass/lift shift, static margin, landing-gear stance, tail-strike clearance, staging, and blueprint JSON drafts (`docs/blueprints/`).
- **Flight Replay (`/flights`)** — Multi-phase 3D orbital and surface trajectory playback over real SCANsat planet terrain with UT-synced multi-craft overlays and time-series telemetry plots from `missions/<slug>/logs/*.jsonl`.

## Workspace Layout

> **MechJeb flies, kRPC reads/triggers, Missions decide.**

- **`fsw/`** — Thin, unit-tested Python wrappers around MechJeb (ascent, maneuvers, rendezvous, landing, aircraft/spaceplane guidance), kRPC telemetry, Trajectories deorbit targeting, SCANsat, science collection, and lossless WebP photo ops.
- **`missions/`** — Self-contained mission folders (`missions/<slug>/{<script>.py, report.md, logs/, screenshots/}`; presence of `report.md` marks a mission archived). Pre-folder Gen-1 career history lives under `missions/archive/`.
- **`mc/`** — **Mission Control V5** (`http://127.0.0.1:8765`): live telemetry cockpit, mission runner with semantic event logs (`SAFE` / `PROMPT` / `ABORT`), flight replay (`/flights`), and **Craft Studio** (`/studio`) for offline 3D blueprint & aerodynamics audits.
- **`mods/`** — Clean tracked KSP mod packages + C# plugin sources only (`OOPS_Parts/GameData/OOPS_Parts/`, `OOPS_Parts/plugin/`, `OOPS_Patches/GameData/`, `part_badges/`, `snacks_fix/`). Zero scratch, renders, or build caches.
- **`scratch/`** — Single gitignored working area: in-progress mod phases (`scratch/<project>/phase{0..4}/*.webp`, `src/`, `build/`), ad-hoc non-mission `/api/photo` snaps (`scratch/photos/`), wireframes, and temp notes — deleted once shipped or closed.
- **`docs/`** — Craft Studio JSON blueprints (`blueprints/`), curated highlight WebPs (`highlights/`), body atlases & landing surveys (`maps/`), and fleet/assembly references (`reference/`).
- **`logs/`** — Gitignored runtime pointers and tool caches only (`latest.log` symlink -> active mission log, `claude/` worker logs, and JSON catalogs/caches).
- **`tools/`** & **`tests/`** — Offline `.craft` Δv/TWR/staging auditor (`inspect_craft.py`), unlocked part catalog (`parts.py`), AST linter (`lint.py`), kRPC API lookup (`krpc_api.py`), save/live status (`status.py`), and unit test suite.
- **`assets/`** — Agency flag and audio cues (`sounds/*.wav`).

## Active Fleet

Full specs, subassembly constraints, and calibrated flight constants live in [docs/reference/fleet.md](docs/reference/fleet.md).

| Vehicle | Class | Capability | Notes |
|---|---|---:|---|
| **Hyperion 1** | `1.875 m` LV | `4.0 t` LKO | Zero-debris smart S2 |
| **Atlas 1** | `2.5 m` LV | `6.0 t` LKO | High-energy lunar/interplanetary upper (`~2,300 m/s` spare) |
| **Atlas 2** | `2.5 m` LV | `27.0 t` LKO | Crew-rated (`Allosaur` + `Iguanodon`) |
| **Kronos 1** | `3.75 m` LV | `57.0 t` LKO | Heavy lifter (`Manatee` + `Vulture`) |
| **Titan 2** | `5.0 m` LV | `150.0 t` LKO | Super-heavy launcher (`5 m` fairing + `7× Vesuvius` S2) |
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
