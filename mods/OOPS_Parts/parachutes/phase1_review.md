# OOPS Aerospace — `PRS` Parachute Recovery System (Hero Pair)
## Phase 1 Rev 2 — Sleek Faceted Mortar Cartridges, Tight Bays & Extraction Kinematics

Open in VS Code Markdown preview (`Ctrl+Shift+V`) to inspect the Rev 2 compact faceted `PRS-RM1 'Levante'` (`0.24 × 0.44 × 0.065 m`), the `PRS-MI12 'Alize'` (`1.25 × 0.20 m`) ultra-slim wafer with honest single-side exit riser, mechanical macros, and the full animated canopy extraction & inflation GIF.

**Phase 1 Rev 2 Revisions Applied:**
1. **Sleek Faceted Aerospace Mortar Cartridges (`~35–40%` tighter & shallower):** Replaced stock-alike rounded pods with crisp chamfered aerospace cartridges (`0.055–0.095 m` thin), CNC dark-titanium beveled end-caps, flush recessed fastener flanges, ultra-flush internal-pin doors (zero external hinge blisters), and nose-cap micro-LED bezels.
2. **Tightly Form-Fitted Mortar Bays (`82%–89%` pack fill):** Eliminated dead bay cavities on both `PRS-RM1` (`86.2%` fill) and `PRS-MI12` (`±32°` compact crescent pocket, `84.5%` fill) so deployed/cut bays reveal purposeful machined mortar piston plates and forged bridle shackles.
3. **Physically Honest Single-Side Exit Riser (`PRS-MI12`):** Replaced the straddling Y-bridle with a bundled Kevlar riser anchored inside the open `+Y` crescent bay mouth, gliding over a rounded stainless-steel exit fairlead lip (`+14.8 mm` clear of `dockingPort2` base shoulder, `+159.7 mm` clear of upper capture rim) at a realistic `5.0°` hang cant.
4. **Full Chute Extraction & Inflation Animation (`p1_04_hatch_anim.gif`):** Animates doors popping open -> mortar ejecting folded bag/riser out of the bay mouth -> reefed semi-deploy streaming -> full billowing vented Disk-Gap-Band canopy dome.

---

## 1. Pure-Python Kinematics & Clearance Verification (`0°..110°`, `1°` steps)

Verified offline via `.venv/bin/python mods/OOPS_Parts/parachutes/test_kinematics.py` (**`7/7` test suites PASS**, `0` collisions across all `8` parametric `PRS` specs):

### 1.1 Compact Faceted Radial Mortar Cartridges (`5` Specs)

| Part | Size (`W × L × D m`) | Min Flat Wall Clear (`0..110°`) | Min `1.25 m` Cyl Clear | Hinge Lip Gap | Mortar Pack Fill | Open Corridor (`105°`) |
|---|---|---:|---:|---:|---:|---:|
| `PRS-BG1 'Mistral'` | `0.18 × 0.34 × 0.055` | `40.1 mm` | `42.9 mm` | `3.3 mm` | `83.7%` | `124.9 mm` |
| `PRS-DR1 'Sirocco'` | `0.20 × 0.38 × 0.060` | `43.8 mm` | `47.2 mm` | `3.3 mm` | `85.2%` | `138.5 mm` |
| **`PRS-RM1 'Levante'`** *(Hero)* | **`0.24 × 0.44 × 0.065`** | **`47.4 mm`** | **`52.4 mm`** | **`3.2 mm`** | **`86.2%`** | **`166.2 mm`** |
| `PRS-BG2 'Tramontane'` | `0.28 × 0.52 × 0.075` | `55.1 mm` | `62.1 mm` | `3.3 mm` | `88.0%` | `195.8 mm` |
| `PRS-RM2 'Monsoon'` | `0.36 × 0.64 × 0.095` | `70.5 mm` | `82.5 mm` | `3.5 mm` | `88.5%` | `255.2 mm` |

### 1.2 Ultra-Slim Inline Stack Wafers & Single-Side Exit Riser (`3` Specs)

| Part | Size (`D × H m`) | `FreeIva` Bore | Axial Port / CM Clear | Radial Rim Clear | Single-Side Riser Clear (Base / Top Rim) | Crescent Pack Fill (Vol) |
|---|---|---:|---:|---:|---:|---:|
| `PRS-MI06 'Zephyr'` | `0.625 × 0.14` | Solid core | `18.0 mm` | `10.6 mm` | `+15.0 / +85.0 mm` (`@5.0°`) | `81.6%` (`3.6 L`) |
| `PRS-DI12 'Chinook'` | `1.250 × 0.16` | `0.660 m` | `20.0 mm` | `15.7 mm` | `+15.3 / +160.2 mm` (`@5.0°`) | `81.5%` (`7.2 L`) |
| **`PRS-MI12 'Alize'`** *(Hero)* | **`1.250 × 0.20`** | **`0.660 m`** | **`22.0 mm`** | **`15.7 mm`** | **`+14.8 / +159.7 mm` (`@5.0°`)** | **`84.5%` (`12.7 L`)** |

---

## 2. `PRS-RM1 'Levante'` — 4-State Compact Faceted Mortar Cartridge (`0.24 × 0.44 × 0.065 m`)

![PRS-RM1 Levante Rev 2 4-State Faceted Cartridge](renders/p1_01_rm1_4state_grid.png)

---

## 3. `PRS-MI12 'Alize'` — 4-State Ultra-Slim Wafer & Honest Single-Side Exit (`1.25 × 0.20 m`)

![PRS-MI12 Alize Rev 2 4-State Wafer and Single-Side Exit](renders/p1_02_mi12_4state_grid.png)

---

## 4. Faceted Cartridge Macros, Tight Mortar Dishes & Single-Side Exit Fairlead Proof

![PRS Phase 1 Rev 2 Mechanical Macros and Clearance Proofs](renders/p1_03_macros_and_clearances.png)

---

## 5. Full Chute Extraction, Reefed Streaming & Canopy Inflation Animation

![PRS-RM1 and PRS-MI12 Full Chute Extraction and Inflation Animation](renders/p1_04_hatch_anim.gif)

---

## 6. Phase 1 Rev 2 Gate Sign-Off

- **Working Blender scenes:** `mods/OOPS_Parts/parachutes/out/prs_rm1_phase1.blend`, `mods/OOPS_Parts/parachutes/out/prs_mi12_phase1.blend`
- **Next step upon approval:** **Phase 2 — PBR Look-Dev & Canopy Shaders** (`materials_pbr.py` authoring `3` housing finishes + `4` custom canopy patterns on skinned Cruciform / Conical Ribbon / Vented Disk-Gap-Band canopies compatible with `preview/src/{physics,canopy_rig}.js`).
