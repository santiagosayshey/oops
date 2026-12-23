# ALR v2 Landing Ring Ground-Truth Reference (Verified Against Live KSP / ReStock / NearFuture / ALR v1)

All numbers below were measured directly from live KSP `1.12.5` binaries (`GameData/ReStock/Assets/Ground/`, `GameData/ReStock/Assets/FuelTank/`, `GameData/NearFutureSpacecraft/Parts/Utility/landingleg-pod/`, `GameData/OOPS_Parts/Parts/ALR/`), `tools/mu_parser.py`, and `mods/OOPS_Parts/plugin/ModuleOOPSArticulatedLeg.cs`. Treat every figure here as authoritative.

---

## 1. Live Reference Assets (in `mods/OOPS_Parts/alr_v2/ref/`)

All PNGs below are **v-flipped** (standard top-origin PNG / Blender OpenGL UV orientation; verified right-side up via the `↓ LEG EXTENDS ↓` stencil on `landinglegpod-1-rgb.png`). Inspect these PNGs directly via `Read` (native vision) before designing geometry, UV layouts, or textures:

| File | Resolution / Mode | Purpose |
|---|---|---|
| `restock-legs-1.png` | `512×512` RGBA | Live ReStock landing leg atlas (`LT-05`, `LT-1`, `LT-2`) diffuse + smoothness alpha |
| `restock-legs-1-rgb.png` | `512×512` RGB | Opaque diffuse albedo (gunmetal housing, silver trim bands, dark hydraulics, brushed rods, footpads) |
| `restock-legs-1-smoothness.png` | `512×512` L | Extracted smoothness map (matte dark hydraulics `~57–62`, mid-satin gunmetal `~94–127`, brushed alloy rods/bolts `~153–170`) |
| `restock-legs-1-n.png` | `512×512` RGBA | Raw decoded DXT5nm normal map (`X` in `A`, `Y` in `G`) |
| `restock-legs-1-n-rgb.png` | `512×512` RGB | Reconstructed OpenGL `+Y` tangent normal (clean crisp grooves, machined grip ribs, recessed hatches; zero sandpaper noise) |
| `restock-ground-1-foil-rgb.png` | `512×256` RGB | Live ReStock MLI foil atlas: desaturated aerospace gold (`u ∈ [0, 0.5]`) & silver (`u ∈ [0.5, 1.0]`) |
| `landinglegpod-1-rgb.png` | `512×512` RGB | Near Future Spacecraft pod leg diffuse (ceramic off-white fairing, honeycomb liner, dark charcoal actuators, stencil) |
| `landinglegpod-1-smoothness.png` | `512×512` L | Near Future pod leg smoothness (uniform matte-satin ceramic `~95–99`, dark actuators `~57–71`, bright trim stripe `~203`) |
| `landinglegpod-1-n-rgb.png` | `512×512` RGB | Near Future pod leg OpenGL `+Y` tangent normal (panel lines, corner rivets, honeycomb liner, structural ribs) |
| `restock-fueltank-125-1-rgb.png` | `1024×1024` RGB | ReStock `FL-T400` 1.25 m tank diffuse parity reference (copied from `parachutes/ref/`) |
| `restock-fueltank-125-1-smoothness.png` | `1024×1024` L | ReStock `FL-T400` tank smoothness (`46/255` matte ceramic paint) |
| `restock-fueltank-125-1-n.png` | `1024×1024` RGBA | ReStock `FL-T400` tank DXT5nm normal map |
| `alr25_v1_flight_metal-smoothness.png` | `2048×2048` L | Current ALR v1 `Flight Metal` smoothness (before/after reference: over-glossy `173` mean + shattered Smart-UV shards) |
| `alr25_v1_dark_thermal-smoothness.png` | `2048×2048` L | Current ALR v1 `Dark Thermal` smoothness (before/after reference: erroneously glossy `169` mean / `212` p90) |

- **Approved Visual Direction:** `mods/OOPS_Parts/alr_v2/renders/concept_c_heavy_truss.jpg` (Heavy Milled Cantilever Truss: matte ReStock ceramic white ring/tank fairing, dark charcoal trim seams, CNC-milled mid-gunmetal A-frame arms with recessed lightening pockets & bolted flanges, bold clevis gussets & shock cylinders, ribbed wide-dish footpads with matte elastomeric ankle boots).
- **Live `.mu` Paths for Side-by-Side Cycles Parity Renders (`io_object_mu.import_mu(coll, path, False, False)`):**
  - `/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData/ReStock/Assets/Ground/restock-leg-1.mu` (`LT-05`)
  - `/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData/ReStock/Assets/Ground/restock-leg-2.mu` (`LT-1`, `rescaleFactor = 1.25`)
  - `/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData/ReStock/Assets/Ground/restock-leg-3.mu` (`LT-2`, `rescaleFactor = 1.25`)
  - `/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData/NearFutureSpacecraft/Parts/Utility/landingleg-pod/landingleg-pod-1.mu`
  - `/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData/ReStock/Assets/FuelTank/restock-fueltank-25-2.mu` (`X200-16` 2.5 m tank)
  - `/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData/ReStock/Assets/FuelTank/restock-fueltank-125-2.mu` (`FL-T400` 1.25 m tank)

---

## 2. Measured `.mu` Shaders & Per-Region RGB / Smoothness Calibration

### 2.1 Measured Live `.mu` Shader Parameters
| Model / Material | Shader | `_Color` | `_SpecColor` | `_Shininess` | Notes |
|---|---|---|---|---:|---|
| `restock-leg-{1,2,3}.mu` (`restock-legs-1`) | `KSP/Bumped Specular` | `(1, 1, 1, 1)` | `(0.50, 0.50, 0.50, 1)` | **`0.05`** | Low shininess + mid-gray spec keeps metallic gunmetal satin, never wet plastic |
| `restock-leg-1.mu` (`restock-ground-1-foil-*`) | `KSP/Bumped Specular (Mapped)` | — | `_SpecTint = 0.08` | **`0.60`** | Uses separate `_SpecMap = restock-ground-1-foil-s` (`u` tiled `0.5` gold / `0.5` silver) |
| `landingleg-pod-1.mu` (`landinglegpod01`) | `KSP/Bumped Specular` | `(1, 1, 1, 1)` | `(0.50, 0.50, 0.50, 1)` | **`0.03174`** | Ceramic fairing + dark actuators on one shared `KSP/Bumped Specular` mat |
| `restock-fueltank-125-2.mu` (White) | `KSP/Bumped Specular` | `(1, 1, 1, 1)` | `(0.7529, 0.7529, 0.7529, 1)` | **`0.30`** | Painted ceramic tanks rely on low Alpha (`46/255`) for matte response |
| `restock-fueltank-25-2.mu` (White / B&W) | `KSP/Bumped Specular` | `(1, 1, 1, 1)` | `(0.7529, 0.7529, 0.7529, 1)` | **`0.30`** | Exact match to `PRS` parachute housing (`_SpecColor 0.7529`, `_Shininess 0.30`) |
| `restock-fueltank-25-2.mu` (Bare Grey) | `KSP/Bumped Specular` | `(1, 1, 1, 1)` | `(0.7529, 0.7529, 0.7529, 1)` | **`0.069`** | Bare metal tank variant drops `_Shininess` sharply to avoid candy sheen |
| **`oops-alr-{0625..375}.mu` (ALR v1 — BAD)** | `KSP/Bumped Specular` | `(1, 1, 1, 1)` | **`(0.80, 0.80, 0.80, 1)`** | **`0.65`** | **Too high on both `_SpecColor` and `_Shininess` — combined with `170–236` Alpha -> wet candy chrome** |

### 2.2 Measured Pixel Stats by Visual Region (sRGB 0–255 / Smoothness Alpha 0–255)
| Source Atlas | Visual Region | Median RGB (`#hex`) | p10–p90 RGB | Smoothness Med (`p10–p90`) |
|---|---|---|---:|---:|
| `restock-legs-1` | Main leg housing (mid-gunmetal) | `(107, 106, 107)` `#6b6a6b` | `104–107` | `127` (`122–129`) |
| `restock-legs-1` | Light silver trim bands (`1` & `2`) | `(137–148, 138–150, 137–148)` `#898a89`–`#949694` | `105–158` | `67–70` (`63–95`) |
| `restock-legs-1` | Brushed light alloy piston/rod | `(123, 123, 123)` `#7b7b7b` | `121–126` | `160` (`152–168`) |
| `restock-legs-1` | Structural bracket / rib light gray | `(107, 107, 107)` `#6b6b6b` | `65–123` | `153` (`117–163`) |
| `restock-legs-1` | Mid-gray structural panel | `(93, 93, 93)` `#5d5d5d` | `79–101` | `94` (`85–104`) |
| `restock-legs-1` | Circular footpad dish & bright rim | `(90, 89, 90)` `#5a595a` | `71–112` | `71` (`52–161`) |
| `restock-legs-1` | Circular bolts / joints / caps | `(115, 117, 115)` `#737573` | `0–137` | `170` (`99–183`) |
| `restock-legs-1` | Dark charcoal hydraulic cylinder | `(63, 62, 63)` `#3f3e3f` | `29–69` | `62` (`47–69`) |
| `restock-legs-1` | Dark recessed frame / pocket | `(51, 51, 51)` `#333333` | `40–74` | `57` (`49–76`) |
| `restock-ground-1-foil` | Gold MLI foil (clean / creases) | `(132, 98, 38)` / `(162, 119, 46)` `#846226`–`#a2772e` | `120–175 / 89–134 / 33–49` | `183` / `137` (`_SpecMap`) |
| `restock-ground-1-foil` | Silver MLI foil (clean / creases) | `(57, 56, 57)` / `(68, 69, 68)` `#393839`–`#444544` | `49–77` | `150` / `109` (`_SpecMap`) |
| `landinglegpod-1` | Ceramic off-white outer fairing | `(195–200, 196–200, 198–200)` `#c3c4c6`–`#c8c8c8` | `195–204` | `95–99` (`93–102`) |
| `landinglegpod-1` | Mid-dark gunmetal inner housing | `(84, 85, 84)` `#545554` | `53–107` | `71` (`47–93`) |
| `landinglegpod-1` | Dark charcoal piston / actuator | `(57, 56, 57)` `#393839` | `26–67` | `57` (`57–57`) |
| `landinglegpod-1` | Bright metallic trim stripe | `(173, 175, 181)` `#adafb5` | `148–216` | `203` (`82–209`) |
| `restock-fueltank-125-1` | ReStock tank ceramic white paint | `(189, 191, 189)` `#bdbfbd` | `181–222` | **`46`** (`45–62`) |
| `restock-fueltank-125-1` | ReStock tank dark painted band | `(49, 49, 49)` `#313131` | `30–65` | **`46`** (`30–46`) |

- **Normal Map Density Reference:**
  - `restock-legs-1-n-rgb.png`: `R ∈ [100, 148]`, `G ∈ [108, 150]`, `2.21%` non-neutral (`>3` from `128`) — surgical, ultra-clean beveled seams and machined grip ribs with zero procedural noise.
  - `landinglegpod-1-n-rgb.png`: `R ∈ [51, 201]`, `G ∈ [40, 211]`, `13.49%` non-neutral — bold recessed hatches, corner rivets, structural seams, honeycomb liner.
  - **Export law:** Author `_NRM.png` as standard 8-bit RGB OpenGL `+Y` tangent normal (`neutral = (128, 128, 255)`) and set `t_bump.type = True` in `io_object_mu` (KSP auto-converts `type=1` PNGs to DXT5nm on load).

### 2.3 Target ALR v2 Shader & Material Calibration (ReStock + `Deferred` Parity)
Use **`KSP/Bumped Specular`** calibrated directly to ReStock (`restock-fueltank-125-2` / `PRS` / `restock-legs-1`):
- **Recommended Shader Constants (hybrid painted ceramic + machined gunmetal/steel part):**
  - `_Color`: `(1.0, 1.0, 1.0, 1.0)`
  - `_SpecColor`: **`(0.7529, 0.7529, 0.7529, 1.0)`** with **`_Shininess = 0.25–0.30`** (matches ReStock tanks & `PRS` housings so ceramic white rings sit seamlessly against `X200`/`FL-T400` tanks, while controlling metallic sheen cleanly via Smoothness Alpha!), **OR** for pure bare-metal leg materials `_SpecColor = (0.50, 0.50, 0.50, 1.0)` + `_Shininess = 0.05–0.12`. Using `_SpecColor = 0.7529`, `_Shininess = 0.28` with disciplined Alpha below matches both tanks AND legs in `Deferred`!
- **Target ALR v2 Albedo & Smoothness Alpha Bands (at `_SpecColor = 0.7529`, `_Shininess = 0.28–0.30`):**
  1. **ReStock Warm-Neutral Ceramic White (tank-matching ring/collar panels & `ReStock White` finish):** `RGB [189–196, 190–197, 189–196]` (`#bebfbe`–`#c4c5c4`), Smoothness **`44–54/255`** (strictly matte paint!).
  2. **CNC-Milled Mid-Gunmetal Alloy (truss arms, clevis yokes, wrap-lugs, footpad ribs):** `RGB [92–114, 93–115, 95–118]` (`#5c5d5f`–`#727376`), Smoothness **`95–130/255`** with directional brushed grain and edge highlights up to `155/255` (NOT `180–200`!).
  3. **Light Brushed Alloy Trim / Machined Rim Flanges:** `RGB [138–156, 140–158, 142–160]` (`#8a8c8e`–`#9c9ea0`), Smoothness **`115–145/255`** (ReStock trim bands drop to `67–75` when painted satin-silver).
  4. **Hard-Chrome / Polished Inner Piston Rod (ONLY sliding piston shaft):** `RGB [165–185, 168–188, 172–192]`, Smoothness **`175–205/255`** (strictly confined to the sliding rod — `< 5%` of UV area!).
  5. **Dark Charcoal Structural Seam Bands / Recessed Lightening Pockets / Hydraulic Cylinders:** `RGB [48–64, 49–65, 51–68]` (`#303133`–`#404144`), Smoothness **`44–65/255`**.
  6. **Matte EPDM Elastomer Ankle Boot / Dust Gaiter:** `RGB [36–46, 37–47, 39–50]`, Smoothness **`16–28/255`**.
  7. **Desaturated Aerospace Gold MLI Accent (subtle foil wrap/telemetry cuff, optional):** `RGB [138–164, 102–122, 38–48]`, Smoothness **`145–175/255`** (never neon yellow!).
  8. **`Dark Thermal` Finish Variant:** Sintered matte charcoal ring & arms `RGB [46–58, 48–60, 52–64]`, Smoothness **`30–48/255`** on TPS shell + **`68–95/255`** on blackened Ti-6Al-4V hardware (ZERO `170–212` mirror-gloss dark panels!).

---

## 3. ALR v1 Failure Diagnosis (Measured Ground Truth)

### 3.1 Catastrophic Mesh & `.mu` File Bloat (`70×–160×` Heavier Than ReStock)
| Part File | Disk Size | Total Verts | Total Tris | Active 4-Leg Tris (Slim + `#1`) | Render Nodes | Colliders | Anim Curves / Keys |
|---|---:|---:|---:|---:|---:|---|---:|
| `restock-leg-1.mu` (`LT-05`) | `286.5 KB` | `4,528` | `4,638` | `3,150` (1 leg bare) | `21` | `2 box, 1 cap` | `46` / `605` |
| `restock-leg-2.mu` (`LT-1`) | `148.1 KB` | `2,376` | `2,318` | `2,318` (1 leg) | `6` | `1 box, 2 cap` | `19` / `341` |
| `restock-leg-3.mu` (`LT-2`) | `376.1 KB` | `7,246` | `2,456` | `2,456` (1 leg) | `6` | `2 cap` | `19` / `251` |
| `landingleg-pod-1.mu` (`NF Pod`) | `188.8 KB` | `2,947` | `2,807` | `2,807` (1 leg) | `15` | `1 mesh, 1 cap, 1 whl` | `90` / `285` |
| **`oops-alr-0625.mu` (v1)** | **`28,459.8 KB` (27.8 MiB)** | **`498,881`** | **`377,964`** | **`69,744`** | `153` | `34 box, 13 cap` | `585` / `29,835` |
| **`oops-alr-125.mu` (v1)** | **`22,849.7 KB` (22.3 MiB)** | **`401,689`** | **`288,000`** | **`50,304`** | `153` | `34 box, 13 cap` | `585` / `29,835` |
| **`oops-alr-1875.mu` (v1)** | **`24,940.2 KB` (24.4 MiB)** | **`439,497`** | **`315,156`** | **`57,480`** | `153` | `34 box, 13 cap` | `585` / `29,835` |
| **`oops-alr-250.mu` (v1)** | **`20,069.2 KB` (19.6 MiB)** | **`351,668`** | **`250,816`** | **`39,104`** | `153` | `34 box, 13 cap` | `585` / `29,835` |
| **`oops-alr-375.mu` (v1)** | **`32,511.9 KB` (31.8 MiB)** | **`577,420`** | **`409,584`** | **`97,440`** | `153` | `34 box, 13 cap` | `585` / `29,835` |

- **Total ALR v1 footprint:** **`128.8 MiB` across 5 `.mu` files (`1,641,520` tris)** + `~35 MiB` of 2048px PNGs (`163 MiB` total).
- **Root Causes of Mesh & Animation Bloat:**
  1. **Zero mesh instancing in `.mu` binary format:** `Legs_3x` + `Legs_4x` + `Legs_6x` = **`13` separate leg rigs** × **`4` footpad variants** inside every `.mu`. Every footpad, sleeve, piston, and brace mesh is serialized **13 independent times**! On `ALR-25`, `Footpad_3_Octagonal` alone is `4,092 × 13 = 53,196` tris; on `ALR-37`, `MidSleeve` is `7,096 × 13 = 92,248` tris.
  2. **Over-tessellated micro-hardware:** Subsurf + hundreds of 3D-modeled socket-head bolts/ribs that are invisible past 1 m (`CompactRimless_Pads` on the tiny `0.625 m` `ALR-06` is `62,972` tris; `UpperWrapLugs_6x` is `18,936` tris!).
  3. **Dense keyframe sampling:** `51` frames (`step=2`) × `585` curves = **`29,835` keyframes** per `.mu` (vs `251–605` on ReStock!).

### 3.2 Measured Texture, Smoothness, Normal & UV Failures on ALR v1 (`ALR-25`)
1. **Candy-Chrome Smoothness Blowout (`export_alr_mu.py` L1656 + L1717–1721):**
   - Shader set `_SpecColor = (0.80, 0.80, 0.80)` and `_Shininess = 0.65`, while bake formula `power(1 - rough, 1.15) * (0.35 + 0.65 * metal)` pushed foreground smoothness to:
     - `alr25_flight_metal_DIFF.png` (foreground `59.5%`): RGB med `(161, 165, 170)`, Smoothness **med `180` / mean `172.8` / p90 `199` / max `240`** — **`70.1%` of pixels in `161–255`**, only **`0.1%` in ReStock `41–100`**!
     - `alr25_dark_thermal_DIFF.png` (foreground `59.5%`): RGB med `(88, 91, 96)`, Smoothness **med `170` / mean `169.0` / p90 `212`** — **`66.1%` of Dark Thermal pixels in `161–255`** (`18.0%` mirror-chrome `211–255`!), reflecting KSP sky as glossy silvery plastic!
2. **Dead Normal Map (`alr25_NRM.png`):**
   - `R` p1–p99 = **`(126, 129)`**, `G` p1–p99 = **`(126, 129)`** — **`99.51%` of pixels are flat neutral `(128, 128, 255)` within ±3 levels**! Zero panel seams, zero bolt dimples, zero machined pocket bevels in normal space.
3. **UV Atomization & Wasted Texel Space:**
   - `40.5%` of the `2048×2048` canvas is dead gray padding (`A = 128`). The remaining `59.5%` is shredded into thousands of tiny Smart-UV-Project triangle shards with `16 px` stairstep dilation bleed — making clean brushed directional grain, panel seams, and stencils (`ALR-25`) impossible.
4. **Low Visual Contrast / Missing ReStock Vocabulary:**
   - Monotonous cool silver-gray (`#a1a5aa`) everywhere with zero ceramic-white contrast panels, zero bold dark charcoal seam bands, zero subtle grime/AO edge read, and thin spindly rods compared to ReStock's chunky hardware proportions.

### 3.3 Concrete ALR v2 Targets
- **Poly Budget:** **`<= 10,000–16,000` active visible tris** for a full 4-leg ring (`~2,000–3,000` tris/leg + `~1,500–2,500` tris ring/lugs, matching `4 × ReStock leg = 9,300–12,600` tris), **`<= 40,000–65,000` total serialized tris** across all B9 variants (`<= 2.5–4.5 MB` `.mu`, down **85–90%** from 20–33 MB!).
- **Animation Budget:** Keep exact closed-form kinematics, downsample linear/cubic curves to `~15–21` keyframe samples (`step=5` or adaptive tolerance, hitting `0, 40, 70, 100` exactly) -> ~60% smaller animation payload.
- **UV & Texture Budget:** Clean intentional seam-unwrapped islands (`>= 75%` packing efficiency, consistent texel density, aligned grain axis), crisp baked Cycles AO + high-relief OpenGL `+Y` normal (`R/G` spanning `~40–215` at panel grooves, bolts, machined recesses), `1024×1024` or `2048×2048` atlas with ReStock-calibrated RGB/Smoothness.

---

## 4. ReStock & NearFuture Scale & Proportion Benchmarks

All part-space bounds below are measured with the `.mu` root transform reset to identity (matching KSP `PartLoader`), and scaled physical dimensions multiply by each `.cfg`'s live `rescaleFactor`:

| Reference Part | `.cfg` `rescaleFactor` | Mass / Crash Tol | Part-Space Raw Bounds (Unity X×Y×Z m) | In-Game Scaled Size (m) | Housing (m) | Main Barrel Ø (m) | Inner Piston Ø (m) | Footpad Ø (m) |
|---|---:|---:|---|---|---|---:|---:|---:|
| **`LT-05`** (`restock-leg-1.mu`) | `1.00` | `0.015 t` / `10 m/s` | `0.394 × 0.847 × 0.280` | `0.39 × 0.85 × 0.28` | `0.16 × 0.61 × 0.20` | **`0.120`** | **`0.049`** | **`0.270`** |
| **`LT-1`** (`restock-leg-2.mu`) | `1.25` | `0.050 t` / `12 m/s` | `0.256 × 0.980 × 0.556` | `0.32 × 1.23 × 0.70` | `0.23 × 0.64 × 0.33` | **`0.217`** | **`0.075`** | **`0.320`** |
| **`LT-2`** (`restock-leg-3.mu`) | `1.25` | `0.100 t` / `12 m/s` | `0.361 × 1.083 × 0.914` | `0.45 × 1.35 × 1.14` | `0.45 × 0.73 × 0.56` | **`0.320`** | **`0.134`** | **`0.340`** |
| **`NF Pod`** (`landingleg-pod-1.mu`) | `1.00` | `0.100 t` / `12 m/s` | `0.594 × 1.963 × 0.708` | `0.59 × 1.96 × 0.71` | `0.59 × 1.92 × 0.71` | **`0.198`** | **`0.102`** | **`0.374`** |

### ALR 5-Tier Family Envelope (Preserving Live `.cfg` Stack Nodes & Kinematics)
| Part ID | VAB Title | Ring Ø | Stack Nodes `±Y` (Unity) | Flange H / Wrap-Lug H | `maxStrokeMeters` | Mass / Crash Tol | Stowed Unity Bounds (`X × Y × Z` m, v1 ref) |
|---|---|---:|---:|---:|---:|---:|---|
| `oops-alr-0625` | `ALR-06 'Surveyor'` | `0.625 m` | `±0.010 m` (size `0`) | `0.04 / 0.12 m` | `0.24 m` | `0.06 t` / `12 m/s` | `0.765 × 0.647 × 0.719` |
| `oops-alr-125` | `ALR-12 'Viking'` | `1.250 m` | `±0.015 m` (size `1`) | `0.07 / 0.20 m` | `0.42 m` | `0.18 t` / `12 m/s` | `1.482 × 1.090 × 1.399` |
| `oops-alr-1875` | `ALR-18 'Phoenix'` | `1.875 m` | `±0.018 m` (size `1`) | `0.09 / 0.26 m` | `0.58 m` | `0.34 t` / `14 m/s` | `2.167 × 1.393 × 2.058` |
| `oops-alr-250` | `ALR-25 'Insight'` | `2.500 m` | `±0.020 m` (size `2`) | `0.12 / 0.34 m` | `0.75 m` | `0.58 t` / `14 m/s` | `2.865 × 1.690 × 2.727` |
| `oops-alr-375` | `ALR-37 'Intrepid'` | `3.750 m` | `±0.025 m` (size `3`) | `0.18 / 0.44 m` | `1.05 m` | `1.25 t` / `15 m/s` | `4.343 × 2.415 × 4.170` |

- **Chunkiness Guideline (from ReStock `LT-1`/`LT-2` & `concept_c_heavy_truss.jpg`):** Size `ALR-25` major members to read boldly at `5–25 m` VAB/flight distance (`~220–250 mm` shock cylinder / milled cantilever truss depth, `~90 mm` knee braces, `~460–600 mm` wide-dish footpads, bold `8–12 mm` chamfers rather than hair-thin `1 mm` micro-bevels).

---

## 5. Exact Verified Blender -> `io_object_mu` -> Unity Stack & Radial Axis Laws

### 5.1 Fundamental `io_object_mu` Coordinate Transform
- **LAW:** `io_object_mu` maps Blender Right-Handed Z-up **`(X, Y, Z)`** -> Unity Left-Handed Y-up **`(X, Z, Y)`**:
  - **Blender `+Z` -> Unity `+Y`** = **UP / NOSE** (stack axis, tank above).
  - **Blender `-Z` -> Unity `-Y`** = **DOWN / ENGINE** (engine bell & ground below).
  - **Blender `+X` -> Unity `+X`** = Right/radial `0°` azimuth.
  - **Blender `+Y` -> Unity `+Z`** | **Blender `-Y` -> Unity `-Z`**.
- **Root Transform Normalization (Important for Parity Renders):** Live ReStock `.mu` files sometimes store arbitrary non-zero scene offsets on the root node (e.g., `restock-leg-1.mu` root at `(-11.154, -3.933, -6.765)`, `restock-leg-2.mu` at `(-11.199, -3.868, -8.015)`). KSP `PartLoader` zeroes the `.mu` root transform on load. In Blender parity scripts, always set `root.location = (0, 0, 0)` immediately after `import_mu(...)`.

### 5.2 Stack-Mounted Ring Axis Law (`ALR`, `attachRules = 1,0,1,1,0`)
- **Stack Seam Plane:** `Z = 0` in Blender (`Y = 0` in Unity).
  - `node_stack_top = 0.0, +h_node, 0.0, 0.0, 1.0, 0.0, size` (in Unity `+Y` = Blender `+Z`).
  - `node_stack_bottom = 0.0, -h_node, 0.0, 0.0, -1.0, 0.0, size` (in Unity `-Y` = Blender `-Z`).
- **Wrap-Collar Envelope:**
  - `Frame_SlimFlange` spans `Z ∈ [-h_node, flange_z_max]` with an open central engine bore (`r_in < R - 0.12 m` on `ALR-25`) and 8 perimeter `MU_COL_BOX` ring colliders leaving the central engine bore 100% clear.
  - Upward wrap-lugs extend along **Blender `+Z` (Unity `+Y`)** at exact tank outer radius `R = D/2` (tucking cleanly flush against the tank above without clipping inside or floating outside).
  - Legs stow folded vertically upward along **`+Z` (Unity `+Y`)** outside `R` (`r_leg_center = R + anchor_a_radial_offset + clevis_axis_offset`) and deploy radially outward & downward toward **`-Z` (Unity `-Y`)** from `30°` (Steep, frame `40`) through `45°` (Nominal, frame `70`) to `60°` (Wide, frame `100`).
- **Azimuth Framing:**
  - `Legs_4x`: `(45°, 135°, 225°, 315°)` | `Legs_3x`: `(90°, 210°, 330°)` | `Legs_6x`: `(0°, 60°, 120°, 180°, 240°, 300°)`.
  - Keep an intermediate `ALRxx_Model` empty directly under `ALRxx_Root` so `B9PartSwitch` `baseTransform = ALRxx_Model` and `io_object_mu` animation root stay invariant (KSP renames the `.mu` root to `model`).

### 5.3 Radial Attach Axis Law (Reference Parts)
- **Standard ReStock Radial (`restock-parachute-radial-1.mu`, `node_attach = 0,0,0, 0,0,-1`):** Blender **`-Y` (Unity `-Z`) = OUTWARD**; Blender **`+Y` (Unity `+Z`) = INWARD** into parent hull.
- **ReStock `LT-05` & NearFuture `landingleg-pod-1` (`node_attach = ..., 1,0,0`):** Unity **`+X` = INWARD** into parent hull, **`-X` = OUTWARD** (`leg1_body` extends `X ∈ [-0.068, +0.094]`, piston/foot out to `-0.295`; `landingleg-pod-1` `Housing` extends `X ∈ [-0.402, +0.190]`).
- **ReStock `LT-1` / `LT-2` (`node_attach = ..., 0, +0.38..0.57, +0.82..0.93` + `initRotation`):** Legacy Squad angled surface attach normal with `initRotation` baked in `.cfg`; do NOT imitate this legacy quirk for new parts.

### 5.4 `ModuleOOPSArticulatedLeg.cs` & `B9PartSwitch` Transform Contract (Must Preserve!)
Verified directly from `mods/OOPS_Parts/plugin/ModuleOOPSArticulatedLeg.cs` and `oops-alr-*.cfg`:
- **Animation Clip:** Single legacy Unity clip named **`ALR_Deploy`** attached on `ALRxx_Model`, duration `~4.0 s` (`frames 0..100`):
  - `t = 0.00` (frame `0`): Stowed straight up (`0°`).
  - `t = 0.40` (frame `40`, `splayMinNorm`): Deployed **Steep (`30°`)**.
  - `t = 0.70` (frame `70`): Deployed **Nominal (`45°`)**.
  - `t = 1.00` (frame `100`, `splayMaxNorm`): Deployed **Wide (`60°`)**.
- **Runtime Telescoping Leg-Length Contract (`0.70×`–`1.35×`):**
  - `ModuleOOPSArticulatedLeg` searches every `Leg*` subtree for exact transform names **`UpperTube`**, **`InnerPiston`**, and **`AnkleGimbal`**.
  - It slides `InnerPiston` along **`LegLocalAxis = Vector3.up` (Unity local `+Y` = Blender local `+Z`)** inside `UpperTube` by `(currentLegLength - 1.0) * maxStrokeMeters`, and translates `AnkleGimbal` in world space by `UpperTube.TransformDirection(Vector3.up) * delta`!
  - **CRITICAL AXIS INVARIANT:** Every `UpperTube`'s **Blender local `+Z`** MUST point strictly along the telescoping leg axis from the upper hinge toward the footpad! Keep `InnerPiston` parented under `UpperTube`, and ensure `InnerPiston` rod length keeps positive engagement inside `MidSleeve`/`UpperTube` across the entire `0.70×`–`1.35×` (`-0.30..+0.35 × maxStrokeMeters`) range!
- **Required `B9PartSwitch` Transform Names (preserved for save compatibility with existing craft):**
  - `legCount`: `Legs_3x`, `Legs_4x`, `Legs_6x`
  - `frameStyle`: `Frame_SlimFlange`, `SlimFlange_Clevises`, `CompactRimless_Pads`
  - `footpadStyle`: `Footpad_1_Saucer`, `Footpad_3_Octagonal`, `Footpad_4_TriLobe`, `Footpad_6_Square`
  - `finish`: `baseTransform = ALRxx_Model`, `shaderProperty = _MainTex` (can add a `ReStockWhite` subtype alongside `FlightMetal` / `DarkThermal` while keeping `FlightMetal` & `DarkThermal` subtype names intact for existing vessels!).
- **Rigid Colliders Only:** Zero `ModuleWheelSuspension`! Use animated primitive `MU_COL_BOX` (ring perimeter + wrap-lugs + flat footpad sole) and `MU_COL_CAPSULE` (`direction = "MU_Z"` -> Unity `Y`, along `MidSleeve` barrel).
