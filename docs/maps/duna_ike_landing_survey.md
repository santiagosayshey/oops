# OOPS Planetary Cartography Report — Duna & Ike Landing Site Survey

- **Survey Date:** Y22 D220 (`2026-12-18`)
- **Orbital Recon Asset:** `Argus Duna` (`100%` Duna SCANsat + `~99.5%` Ike SCANsat `1232×616` Rectangular exports)
- **Quantitative Verification:** `tools/survey_body.py` — `144×69` (`9,936`-cell) kRPC `CelestialBody` global grid + `7×7` (`±0.9°`) micro-pad flatness search + `5×5` exact `surface_normal` vs `msl_normal` touchdown footprint verification (`±1.5 km` on Duna, `±0.8 km` on Ike) and radial biome-proximity scans (`5 / 10 / 25 / 50 km`).
- **Interactive Layered Atlases (open in browser for layer opacity sliders & live cursor telemetry):**
  - [Duna Interactive Layered Atlas](../maps/duna_atlas.html)
  - [Ike Interactive Layered Atlas](../maps/ike_atlas.html)

---

## 1. Executive Summary & Recommended Campaign Pairings

### Duna — Equatorial Corridor Selection
Duna's thin atmosphere (`0.067 atm` at `0 m`, `~3 km` scale height) makes **low elevation (`< 1,000 m`, `>= 90%` sea-level air density)** the single biggest driver for RealChute braking, while **low latitude (`|lat| <= 10–15°`)** keeps Duna ascent to a `100 km` equatorial station free of plane-change tax.

- **Primary Crewed / Rover Hub Recommendation — `Duna H1` (`0.90°S, 19.10°W`, `Midland Sea`):**
  - Virtually dead on the equator (`-0.90°`), low basin floor (`388 m`, **`96%` SL air density**), flattest verified Duna touchdown footprint (**`3.90° mean / 7.05° max`** across `±1.5 km`), and **`3` distinct biomes within `25 km`** (`Midland Sea` `0 km`, `Midland Canyon` `20 km`, `Lowlands` `25 km`, plus `Midlands` `50 km`).
- **Best Separate-Biome `Ares 3` Proving Site Options:**
  - **Paired with `H1` -> `Duna P1` (`10.00°N, 1.60°W`, `Midland Canyon`, `568 m`, `94%` air, `5.46° / 9.49°`, `115 km NE`):** Tests the same central basin corridor while leaving `H1`'s `Midland Sea` and `Lowlands` untouched.
  - **Cleanest Flat Separate-Biome Option -> `Duna P4` (`6.60°N, 89.70°E`, `Lowlands`, `560 m`, `94%` air, `4.28° / 7.48°`):** Uses `Lowlands` (already tagged by `Ares 1`'s probe telemetry) on a flat equatorial floor, leaving **both** `Midland Sea` and `Midland Canyon` at `H1` / `H2` `100%` untouched for the rover and crewed `Ares 4`.
  - **Tightest Rover Sprint Corridor -> `Duna H3` (`8.40°S, 55.90°W`, `Midland Sea`, `275 m`, `97%` air) + `P3` (`12.20°S, 65.60°W`, `Lowlands`, `57 km W`):** Lowest elevation on the board (`97%` air) with `Western Canyon` just **`5 km`** from touchdown, while `P3` sits in `Lowlands` `57 km` west leaving both `Midland Sea` and `Western Canyon` untouched.

### Ike — Flat Basin & Multi-Biome Hopper Selection
Ike (`R = 130 km`, `1.10 m/s²`, airless) has peaks up to `12.7 km` and widespread `8–18°` ridge slopes (red zones on the atlas). Micro-pad refinement isolated **5 hemisphere-spanning flat basins (`1.9–5.4°` mean slope)**:

- **Safest First Landing (`Ares 3` `Phoebe-Ike-P`) — `Ike H1` (`6.60°S, 30.90°E`, `Lowlands`, `812 m`, `2.01° mean / 3.87° max`)** OR **`Ike P2` (`8.40°S, 79.10°W`, `Lowlands`, `3,512 m`, `1.93° mean / 3.73° max`):** Both are billiard-table low-latitude basins with zero cliff hazard in a `±0.8 km` touchdown box.
- **Best Multi-Biome Reusable Hopper Hub — `Ike H2` (`9.10°S, 51.90°W`, `Central Mountain Range`, `5,874 m`, `1.99° mean / 4.73° max`):** Wide flat highland plateau with **`3` biomes within `15 km`** (`Central Mountain Range`, `Lowlands`, `Midlands`), paired `61 km W` with `P2` (`1.93° / 3.73°`).
- **Highest Biome Density (`4` biomes within `20–25 km`) — `Ike H4` (`19.70°S, 175.90°E`, `2.54° / 7.81°`)** and **`Ike H3` (`15.90°N, 116.60°W`, `3.81° / 8.04°`)**.

---

## 2. Duna Canonical Layered Atlas & Candidate Landing Zones

![Duna Canonical Layered Atlas](../maps/duna_layered_atlas.png)

![Duna Candidate Landing Zones Zoom](../maps/duna_candidates_zoom.png)

### Duna Hub / Rover Corridors (`H1`–`H5`)
| ID | Lat | Lon | Biome | Elev (m) | Air % SL | `5×5` Mean / Max Slope | Biomes (`10/25/50 km`) | Nearest Rover Biomes |
|---|---:|---:|---|---:|---:|---:|---:|---|
| **`H1`** | `-0.90°` | `-19.10°` | Midland Sea | `388` | **`96%`** | **`3.90° / 7.05°`** | `1 / 3 / 4` | Midland Sea (`0 km`), Midland Canyon (`20 km`), Lowlands (`25 km`), Midlands (`50 km`) |
| **`H2`** | `+14.70°` | `+6.90°` | Midland Canyon | `385` | **`96%`** | `4.55° / 7.60°` | `1 / 3 / 4` | Midland Canyon (`0 km`), Midland Sea (`15 km`), Lowlands (`25 km`), Midlands (`35 km`) |
| **`H3`** | `-8.40°` | `-55.90°` | Midland Sea | `275` | **`97%`** | `4.24° / 9.63°` | `2 / 2 / 5` | Midland Sea (`0 km`), Western Canyon (`5 km`), Highlands (`50 km`), Lowlands (`50 km`) |
| **`H4`** | `+14.10°` | `+70.30°` | Midland Sea | `1,064` | `89%` | `5.25° / 8.92°` | `2 / 2 / 3` | Midland Sea (`0 km`), Lowlands (`10 km`), Midlands (`50 km`) |
| **`H5`** | `+8.40°` | `-125.00°` | Lowlands | `2,038` | `81%` | `5.24° / 8.45°` | `1 / 1 / 2` | Lowlands (`0 km`), Midlands (`50 km`) |

### Duna Paired Separate-Biome `Ares 3` Proving Sites (`P1`–`P5`)
| ID | Paired Hub | Dist / Bearing | Lat | Lon | Biome | Elev (m) | Air % SL | `5×5` Mean / Max Slope | Untouched Hub Biomes (`<= 25 km`) |
|---|---|---|---:|---:|---|---:|---:|---:|---|
| **`P1`** | `H1` | `115 km` NE | `+10.00°` | `-1.60°` | Midland Canyon | `568` | `94%` | `5.46° / 9.49°` | Midland Sea, Lowlands |
| **`P2`** | `H2` | `49 km` E | `+15.00°` | `+15.90°` | Midland Sea | `372` | `96%` | `5.13° / 8.68°` | Midland Canyon, Lowlands |
| **`P3`** | `H3` | `57 km` W | `-12.20°` | `-65.60°` | Lowlands | `1,939` | `81%` | `3.99° / 9.48°` | Midland Sea, Western Canyon |
| **`P4`** | `H4` | `114 km` E | `+6.60°` | `+89.70°` | Lowlands | `560` | **`94%`** | **`4.28° / 7.48°`** | Midland Sea |
| **`P5`** | `H5` | `65 km` NE | `+13.10°` | `-114.10°` | Midlands | `3,148` | `71%` | `4.82° / 13.29°` | Lowlands |

---

## 3. Ike Canonical Layered Atlas & Candidate Landing Zones

![Ike Canonical Layered Atlas](../maps/ike_layered_atlas.png)

![Ike Candidate Landing Zones Zoom](../maps/ike_candidates_zoom.png)

### Ike Hub / Multi-Biome Sites (`H1`–`H5`)
| ID | Lat | Lon | Biome | Elev (m) | `5×5` Mean / Max Slope | Biomes (`10/25/50 km`) | Nearest Biomes |
|---|---:|---:|---|---:|---:|---:|---|
| **`H1`** | `-6.60°` | `+30.90°` | Lowlands | `812` | **`2.01° / 3.87°`** | `1 / 2 / 3` | Lowlands (`0 km`), Midlands (`20 km`), Western Mountain Ridge (`35 km`) |
| **`H2`** | `-9.10°` | `-51.90°` | Central Mountain Range | `5,874` | **`1.99° / 4.73°`** | `1 / 3 / 3` | Central Mountain Range (`0 km`), Lowlands (`15 km`), Midlands (`15 km`) |
| **`H3`** | `+15.90°` | `-116.60°` | Central Mountain Range | `5,662` | `3.81° / 8.04°` | `2 / 4 / 4` | Central Mountain Range (`0 km`), Midlands (`5 km`), Eastern Mountain Ridge (`20 km`), Lowlands (`25 km`) |
| **`H4`** | `-19.70°` | `+175.90°` | South Eastern Mountain Range | `7,235` | **`2.54° / 7.81°`** | `2 / 4 / 4` | South Eastern Mountain Range (`0 km`), Eastern Mountain Ridge (`10 km`), Midlands (`15 km`), Lowlands (`20 km`) |
| **`H5`** | `-1.90°` | `+76.90°` | Midlands | `3,134` | `5.41° / 9.33°` | `1 / 3 / 3` | Midlands (`0 km`), Lowlands (`25 km`), Western Mountain Ridge (`25 km`) |

### Ike Paired Separate-Biome Proving Sites (`P1`–`P5`)
| ID | Paired Hub | Dist / Bearing | Lat | Lon | Biome | Elev (m) | `5×5` Mean / Max Slope | Untouched Hub Biomes (`<= 25 km`) |
|---|---|---|---:|---:|---|---:|---:|---|
| **`P1`** | `H1` | `128 km` W | `+6.60°` | `-24.10°` | Central Mountain Range | `6,558` | `4.97° / 14.41°` | Lowlands, Midlands |
| **`P2`** | `H2` | `61 km` W | `-8.40°` | `-79.10°` | Lowlands | `3,512` | **`1.93° / 3.73°`** | Central Mountain Range, Midlands |
| **`P3`** | `H3` | `70 km` W | `+10.90°` | `-147.80°` | Lowlands | `3,436` | `3.67° / 7.51°` | Central Mountain Range, Midlands, Eastern Mountain Ridge |
| **`P4`** | `H4` | `53 km` NE | `-1.60°` | `-169.10°` | Midlands | `4,563` | `3.64° / 8.71°` | South Eastern Mountain Range, Eastern Mountain Ridge, Lowlands |
| **`P5`** | `H5` | `84 km` E | `+5.00°` | `+113.40°` | South Eastern Mountain Range | `6,876` | `3.23° / 7.81°` | Midlands, Lowlands, Western Mountain Ridge |

---

## 4. Campaign Execution Notes (`Ares 3` Mini-Gateway -> `Ares 4` Crewed Station)
1. **Duna Science Preservation:** `Ares 1` only transmitted `telemetryReport@SrfLanded` in `Lowlands`. Sending `Ares 3`'s `Phoebe-Duna-P` to **`P4` (`Lowlands`, `560 m`, `94%` air, `4.28° / 7.48°`)** or **`P1` (`Midland Canyon`, `568 m`, `94%` air)** validates RealChute descent + ascent to `100 km` LDO while leaving **`H1` (`0.90°S, 19.10°W`, `Midland Sea`)** and its `20–25 km` rover ring intact for the Duna Science Rover and crewed `Ares 4`.
2. **Ike Reusable Hopper Order:** `Phoebe-Ike-P` can hit **`Ike P2` (`8.40°S, 79.10°W`, `Lowlands`, `1.93° / 3.73°`)** or **`Ike H1` (`6.60°S, 30.90°E`, `Lowlands`, `812 m`, `2.01° / 3.87°`)** first, return to `Ares 3`'s `100 km` LDO Mini-Hub, refuel, and optionally hit **`Ike H2` (`Central Mountain Range`, `1.99° / 4.73°`)** or **`Ike H4` (`South Eastern Mountain Range`, `2.54° / 7.81°`)** on a second sortie — banking Set 1 for `Ares 4`'s orbital lab and loading Set 2 onto the `4× ESU` uncrewed Return Pod.
3. **Reproducing / Extending This Survey:** Any future 100%-mapped body (`Eve`, `Gilly`, `Laythe`, `Vall`, `Tylo`, `Mun`, `Minmus`) can be surveyed with `.venv/bin/python tools/survey_body.py --fetch --render --body <Body>`.
