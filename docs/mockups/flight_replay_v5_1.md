# OOPS Mission Control V5.1 — Multi-Phase 3D Orbital Flight Replay Spec

> Backwards-compatible upgrade to `fsw/recorder.py`, `mc/server/`, and `mc/web/` (`/flights`).
> Existing V4/V5 atmospheric `.jsonl` recordings (`Orion_1`, `Orion_2`, `Helios_FT_1`, `Daedalus_*`) continue loading seamlessly into the `Tactical Surface` view with zero migration.

---

## 1. UI Wireframe (`/flights`)

Matches Mission Control V5's sharp monochrome cockpit aesthetic (`Chakra Petch` headings, `0px/2px` radii, Craft Studio `Display ▾` popover pattern):

```text
+---------------------------------------------------------------------------------------------------+
| FLIGHT REPLAY  [Orion 2 (2026-12-15) v]   [+ Overlay Craft (2) v]        [Display v]  [Auto-Cut]  |
+---------------------------------------------------------------------------------------------------+
| PHASES:  [ALL]  [01 Ascent]  [02 Kerbin Orbit]  [03 TMI Transfer]  [04 Minmus Ops]  [05 Reentry]  |
| VIEW:    ( Tactical Surface )  ( *Orbital: Minmus* )  ( System Transfer )  ( Airless Landing )    |
+-----------------------------------------------------------------------+---------------------------+
|                                                                       | PHASE METRICS             |
|   [BODY: MINMUS  R=60 km]              [X-RAY ON]  [TARGET: ORION 2]  | Body      Minmus          |
|                                                                       | Phase     Minmus Ops      |
|                          . - ~ ~ - .                                  | Alt       45.0 km         |
|                      , '   .--.      ' ,                              | Ap / Pe   45.0 / 44.9 km  |
|                    ,     .'    '.  *Pe   ,                            | Inc       85.0 deg        |
|                   ,     /  (  )  \        ,  <-- Kepler arc (solid)   | Vel       139.2 m/s       |
|                   ,     \   ''   /  ===   ,  <-- Burn segment (hi)    | Stage dV  898 m/s         |
|                    ,     '.____.'  /     ,                            | Fuel      78%             |
|                      ,    *Ap     /    ,                              |                           |
|                        ' - , _ , - '   <-- Target orbit (dashed)      | OVERLAYS (synced by UT)   |
|                                                                       | [x] Orion 2        (solid)|
|   (OrbitControls: drag=orbit, scroll=zoom, R=reset, 1-4=view mode)    | [x] Orion 2 Phoebe (cyan) |
|                                                                       | [ ] Orion 2 S2     (dim)  |
+-----------------------------------------------------------------------+---------------------------+
| [|> Play] [1x|10x|100x|Phase]  |===*======o========o==========|  MET +2d 04:12:30  UT 41,280,192  |
|                                  Liftoff  Capture  Touchdown                                      |
+---------------------------------------------------------------------------------------------------+
| SYNCHRONIZED uPLOT CHARTS (phase-adaptive 2x2 grid — zooms cleanly to active Phase Pill)          |
| [ Chart 1: Ap / Pe (km) ]   [ Chart 2: Speed (m/s) ]   [ Chart 3: Inc / Alt ]  [ Chart 4: dV % ]  |
+---------------------------------------------------------------------------------------------------+
```

### `Display ▾` Popover (All Toggleable, Persisted in `localStorage`)
```text
+----------------------------------+
| PLANET RENDERING                 |
|  ( ) Solid   (*) X-Ray Wireframe |
|  Terrain: ( ) Smooth (*) SCANsat |
|  Relief:  (*) 1x     ( ) 2x      |
|  [x] Atmosphere Shell (70 km)    |
|  [x] Day/Night Terminator Line   |
|  [x] Equatorial Grid             |
|  Scale (Transfer): ( ) 1:1 (*) Sym
|----------------------------------|
| TRAJECTORY & OVERLAYS            |
|  [x] Burn Segments (accent)      |
|  [x] Ap / Pe & SOI Pins          |
|  [x] Event Markers (clustered)   |
|  [x] Target Vessel Orbit + Dot   |
|  [x] Velocity / Burn Vectors     |
|  [x] Multi-Craft UT Sync         |
+----------------------------------+
```

---

## 2. Four Switchable 3D View Modes

1. **`Tactical Surface` (Local KSC / Runway ENU — existing V5 view, preserved):**
   - Used for atmospheric `Ascent`, `Aircraft`, and `Reentry` phases (`alt < atmo_depth`).
   - Renders KSC/runway ground grid (`~100 km` box), curtain drop lines, attitude arrow/pose, clustered staging/chute pins.
   - `uPlot` 2×2: `Altitude / Speed`, `Mach / Dynamic Q`, `Pitch / AoA`, `Throttle / G-Force`.
2. **`Single-Body Orbital` (1:1 Body-Centered — Kerbin, Mun, Minmus, Duna, Ike, etc.):**
   - Focused celestial body centered at Three.js `(0, 0, 0)` (all vessel coords subtracted in JS `float64` before `Float32` WebGL).
   - **Solid** or **X-Ray Wireframe** sphere (`R_kerbin=600 km`, `R_mun=200 km`, `R_minmus=60 km`, etc.), optional translucent atmosphere shell (`70 km` Kerbin / `50 km` Duna), subtle terminator shading.
   - Renders **analytical Keplerian conic arcs** between burn/SOI keyframes (razor-sharp ellipses/hyperbolas instead of jagged warp chords), with powered burn arcs highlighted and `Ap`/`Pe`/SOI/dock pins.
   - Optional **Target Vessel** orbit ring + live UT-synced marker (e.g. `Hestia 1` or `Athena 2`).
   - `uPlot` 2×2: `Apoapsis / Periapsis`, `Orbital Speed`, `Inclination / Eccentricity`, `Stage dV / Fuel %`.
3. **`System Transfer` (Parent-Body System — Kerbin-Mun-Minmus or Sun-Kerbin-Duna):**
   - Centers on the shared parent body (`Kerbin` for cis-lunar/Minmus TMI, `Sun` for interplanetary).
   - Shows true orbital paths of Kerbin, Mun, Minmus (or Sun, Kerbin, Duna, Eve, Jool) and spacecraft transfer trajectory across SOI transitions.
   - Default **`Symbolic`** planet scale (crisp readable wireframe spheres + halos so `R=60 km` Minmus isn't a `1 px` speck at `47,000 km` zoom) with a **`1:1`** toggle for true-scale inspection.
   - `uPlot` 2×2: `Distance from Parent (Mm)`, `Velocity (m/s)`, `Remaining dV`, `Throttle / Thrust`.
4. **`Airless Landing / Hop` (Local Landing-Zone ENU — `~20 km` box):**
   - Centers on touchdown / surface-hop centroid (`Flats` / `Lowlands` on Minmus, Mun, Ike).
   - Shows braking descent arc, multi-biome hop trajectory, touchdown pins, and `EP-18` ascent liftoff curve.
   - `uPlot` 2×2: `Radar AGL`, `Vspd / Hspd`, `Throttle`, `Pitch`.

### Playback & Time Compression
- **Phase Pills** automatically zoom the scrubber and charts to that phase's `[t_start, t_end]` window.
- **`Phase` Playback Speed** compresses long coast/warp gaps (e.g. 50-hour TMI coast plays smoothly over ~6 s) while playing active burns, ascent, landing, and docking near real-time (`1x` / `4x`).
- **`Auto-Cut` Toggle:** When playing `[ALL]`, smoothly switches view modes as the scrubber crosses phase boundaries (`Ascent -> Kerbin Orbit -> TMI Transfer -> Minmus Ops -> Reentry`).

---

## 3. Adaptive Full-Mission Recorder (`fsw/recorder.py` — Schema v2)

`Mission` starts and stops a single continuous `FlightRecorder` per run (superseding the ascent-only start in `ascent.py`, while `aircraft.py` continues feeding aero fields seamlessly).

### Header Line (backwards-compatible superset of v1)
```json
{
  "type": "meta",
  "schema": 2,
  "mission": "Orion 2",
  "mission_group": "orion_2",
  "vessel": "Orion 2",
  "kind": "mission",
  "started_at": "2026-12-15T04:11:28",
  "ut_start": 41120400.5
}
```

### Adaptive Sampling Rules (keeps a 10-day Apollo flight to `~1,500–2,500` rows / `~300 KB`)
- **High-rate (`1.0 Hz`):** `alt < atmo_depth`, `thrust > 0.1 kN`, `situation in (pre_launch, flying, landed, sub_orbital)`, or active `ascent` / `landing` / `docking` / `reentry`.
- **Sparse Keplerian (`10 s` wall-clock heartbeat + forced sample on every step transition, burn start/end, SOI change, warp start/stop, staging, docking):** records exact KSP `ut`, `body`, `phase`, `sit`, and the 6 Keplerian elements (`sma`, `ecc`, `inc`, `lan`, `argp`, `ma`), plus `ap`, `pe`, `vel`, `dv`, `fuel_pct`, `lat`, `lon`, `alt`, `radar`, and optional compact `tgt` (`{name, sma, ecc, inc, lan, argp, ma}` when a target vessel is selected during rendezvous/docking).
- **Zero-risk background sampling:** Driven cleanly from existing FSW loops (`ascent`, `maneuver`, `warp`, `rendezvous`, `landing`, `reentry`, `mission.step`) — no separate high-frequency kRPC polling thread fighting MechJeb.

---

## 4. Multi-Craft Composite Replay (UT-Synced Overlays)

- Every recording carries exact KSP `ut` (`sc.ut`) and `mission_group` (auto-inferred from script prefix, e.g. `orion_2_phoebe` -> `orion_2`, `orion_2_s2_disposal` -> `orion_2`).
- `mc/server` exposes `/api/flights/{id}/related` returning any other flights sharing `mission_group` or overlapping `[ut_start, ut_end]`.
- In `/flights`, the **`+ Overlay Craft`** dropdown toggles sibling craft on/off — all tracks interpolate cleanly onto the primary playback `ut` clock (e.g. watching `Athena 2` orbit Minmus at `45 km` while `Phoebe 2` lands on `Flats`, hops to `Lowlands`, stages `EP-18`, and climbs to dock at `45 km`).

---

## 4.5 Real 3D Planet Terrain Meshes (SCANsat-Driven)

- Source: `GameData/SCANsat/PluginData/<Body>_elevation_*.png` (verified pure linear grayscale equirectangular heightmaps: `Minmus_elevation_720x360.png`, `Mun_elevation_720x360.png`, `Kerbin_elevation_720x360.png` already on disk; any newly scanned planet automatically upgrades when exported from SCANsat).
- Server endpoint: `GET /api/terrain/{body}` downsamples the SCANsat grayscale PNG cleanly (e.g. `180 × 90` = `16,200` floats/uint8 normalized `[0..1]`, plus body `radius_m`, `min_alt_m`, `max_alt_m`, `atmo_m`, `source: "scansat" | "smooth"`), cached in memory.
  - Known body altitude ranges (meters): `Kerbin` (`0 .. 6764`, clamped >= sea level `0` for oceans), `Mun` (`-248 .. 7061`), `Minmus` (`0 .. 5725`), `Duna` (`124 .. 8264`), `Ike` (`-200 .. 12750`), `Eve` (`0 .. 7540`), `Gilly` (`1500 .. 6400`).
- Three.js rendering:
  - **Single-Body Orbital:** Displaces a `180 × 90` sphere mesh radially by `R + h(lat, lon) * reliefScale` (`1×` or `2×`), supporting both **Solid** (monochrome elevation-shaded) and **X-Ray Wireframe** (translucent ghost mesh + wireframe ridges) modes, plus `Terrain: Smooth | SCANsat` toggle.
  - **Airless Landing / Hop:** Samples a local `48 × 48` height patch around the landing/hop centroid directly from the body's SCANsat elevation map (or embedded LZ terrain samples if present) so landing descents and biome hops render over actual 3D Minmus/Mun ridges and flat lakebeds.

---

## 5. Clean Implementation Split (2 Parallel Agents)
1. **Stage 1 (`fsw/recorder.py` + `fsw/mission.py` + light hook points in `maneuver.py`/`warp.py`/`rendezvous.py`/`landing.py`/`reentry.py`):** Schema v2 adaptive orbital recording + `mission_group` + optional `tgt` Kepler snapshot + full backwards compatibility with v1.
2. **Stage 2 (`mc/server/` + `mc/web/` `/flights`):** Phase auto-segmentation API, `/related` multi-craft endpoint, 4-mode Three.js viewport (with X-Ray wireframe spheres, analytical Kepler arcs, target track, UT-synced multi-craft overlays, `Display ▾` popover), and phase-adaptive `uPlot` charts.
