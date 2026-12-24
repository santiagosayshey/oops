# ALR v2 Engine Mounts & Aft Tank Domes Ground-Truth Reference (Verified Against Live ReStock / MakingHistory / NFLV)

All numbers below were measured directly from live KSP `1.12.5` binaries (`GameData/ReStock/Assets/Coupling/`, `GameData/ReStock/Assets/FuelTank/`, `GameData/ReStock/Assets/Structural/`, `GameData/ReStock/PatchesMH/`, `GameData/ReStockPlus/Parts/Coupling/`, `GameData/SquadExpansion/MakingHistory/`, `GameData/NearFutureLaunchVehicles/Parts/Structural/Mounting/`, `GameData/NearFutureLaunchVehicles/Parts/FuelTank/`) using `tools/mu_parser.py` (with full v4/v5 material property parsing) and V-flipped DXT5nm `.dds` decodes (`MAE = 0.000` vs `ref/restock-legs-1-n-rgb.png`). Treat every figure here as authoritative for the `ALR-25` / `ALR-37` / `ALR-50` engine mount redesign.

---

## 1. Live Reference Assets (in `mods/OOPS_Parts/alr_v2/ref/mounts/`)

All PNGs below are **v-flipped** (standard top-origin PNG / Blender OpenGL UV orientation, matching `ref/ground_truth.md`). Normal maps (`*-n-rgb.png`) are unpacked from Unity DXT5nm (`X` in `A`, `Y` in `G`, `R = 255`) into standard 8-bit RGB OpenGL `+Y` tangent normals (`neutral = (128, 128, 255)`).

### 1.1 Underside 3D Contact Sheets (Rendered Directly from Live `.mu` Meshes + Decoded `.dds`)
| File | Resolution | Contents |
|---|---:|---|
| `live_restock_mounts_underside.png` | `1990×750` | 3/4 underside + plan underside of live ReStock `EP-25` Flat (`N4`), `EP-25` Boattail (`N5`), `EP-37` Boattail (`N5`), `EP-50` Boattail (`N9`), `2.5 m / 3.75 m` Orange SOFI Aft Dome, and `5 m` Aft Dome (`restock-endcap-5-1`) |
| `live_nflv_mounts_underside.png` | `2490×710` | 3/4 underside + plan underside of live NFLV `NR-L1 Energia` (6× pod), `NR-L2 SLS` (4× boattail), `NR-L3 New Glenn` (7×), `NR-L4 Superheavy` (19×), `NR-U1 Starship` (12+6), `NR-U2 Vulkan` (8+1 gold foil donut), `NR-U3 S-II Cone` (7×), and ReStock `Saturn V` (`Size4_EngineAdapter_01`, 5×) |

### 1.2 Decoded Texture Atlases (`-rgb.png`, `-smoothness.png`, `-n-rgb.png`, `-specmap.png`)
| Stem | Native Res | Stored Res | Source `.dds` & Role |
|---|---:|---:|---|
| `restock-engineplates-1` | `2048×1024` | `2048×1024` | ReStock `EP-25` / `EP-37` / `EP-50` flat plates & boattails (gunmetal blast dividers, dark curved baseplates, waffle ribs, ceramic white / metal / SOFI orange outer rims) |
| `restock-fueltank-375-2` | `1024×1024` | `1024×1024` | ReStock `2.5 m` & `3.75 m` aft tank domes (`restock-endcap-fueltank-{25,375}-orange`), plus `3.75 m` hollow/skeletal adapters |
| `restock-fueltank-5-endcap-1` | `1024×1024` | `1024×1024` | ReStock & NFLV `5 m` aft cryogenic tank domes (`restock-endcap-5-{1,2,3}`), riveted alloy polar manhole, arched lightening-hole ribs, dark waffle-grid skirt panels, feedline pipes |
| `restock-fueltank-5-1` | `4096×4096` | `1024×1024` | ReStock `5 m` tanks & `Saturn V` engine cluster adapter (`restock-fueltank-saturn-engine-1`); pixel stats below measured at native `4096×4096`, PNGs downscaled to `1024²` |
| `restock-multicoupler-1` | `1024×2048` | `1024×2048` | ReStock `TVR-200L/300L/400L` `2.5 m -> 1.25 m` bi/tri/quad coupler shells & machined endcaps (`1024×1024` normal) |
| `nflv-clusters-1` | `2048×2048` | `2048×2048` | NFLV `5 m` lower booster cluster mounts (`NR-L1` Energia, `NR-L2` SLS, `NR-L3` New Glenn, `NR-L4` Superheavy): tiled slate heatshield, waffle bays, ceramic white/charcoal skirts |
| `nflv-clusters-2` | `2048×2048` | `2048×2048` | NFLV `5 m` upper/heavy mounts (`NR-L4`, `NR-U1` Starship, `NR-U2` Vulkan, `NR-U3` S-II): stepped gimbal cups, conical thrust ribs, color-coded plumbing, gold MLI foil (`+ -specmap.png`) |
| `nflv-clusters-3` | `2048×2048` | `2048×2048` | NFLV `7.5 m` heavy lower mounts (`ER-L1` 17-engine ITS/BFR, `ER-L2` 7-podded): deep waffle-grid thrust cavities, conical baffles, heavy skirt rings |
| `nflv-clusters-4` | `2048×2048` | `2048×2048` | NFLV `7.5 m` upper truss/conical mounts (`ER-U1` ITS, `ER-U2` Ares/EDS): fluted interstages, tubular truss rings, exposed internal orange domes |

### 1.3 Live `.mu` Paths for Side-by-Side Blender Parity Renders (`io_object_mu`)
- **ReStock Engine Plates:** `/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData/ReStock/Assets/Coupling/restock-engineplate-{25,375,5}-1.mu`
- **ReStock Aft Tank Domes:** `.../GameData/ReStock/Assets/FuelTank/restock-endcap-fueltank-{25,375}-orange.mu`, `restock-endcap-5-{1,2,3}.mu`, `restock-fueltank-saturn-engine-1.mu`
- **ReStock 3.75 m Adapters & 2.5 m Multicouplers:** `.../GameData/ReStock/Assets/FuelTank/restock-adapter-375-{multi,hollow,skeletal}-1.mu`, `.../GameData/ReStock/Assets/Structural/restock-multicoupler-25-125-x{2,3,4}.mu`
- **NFLV 5 m & 7.5 m Cluster Mounts:** `.../GameData/NearFutureLaunchVehicles/Parts/Structural/Mounting/nflv-cluster-mount-{lower-5-{1,2,3,4},upper-5-{1,2,3},lower-75-{1,2},upper-75-{1,2}}.mu`

---

## 2. Measured `.mu` Shaders & Per-Zone RGB / Smoothness Calibration

### 2.1 Measured Live `.mu` Shader Parameters
| Model / Material | Shader | `_Color` | `_SpecColor` | `_Shininess` | Textures / Notes |
|---|---|---|---|---:|---|
| `restock-engineplate-{25,375,5}-1.mu` (`restock-engineplates-1` & `-shrouds`) | `KSP/Bumped Specular` | `(1,1,1,1)` | `(0.50, 0.50, 0.50, 1)` | **`0.05`** | Identical to `restock-legs-1`; shrouds remap `blank` -> `restock-structural-tubes-1` via `MODEL{}` |
| `restock-endcap-fueltank-{25,375}-orange.mu` (`restock-fueltank-375-2`) | `KSP/Bumped Specular` | `(1,1,1,1)` | `(0.7529, 0.7529, 0.7529, 1)` | **`0.30`** | Shared across 2.5 m & 3.75 m domes (`nflv-fueltank-375-endcap-1.mu` drops `_Shininess` to `0.07`) |
| `restock-endcap-5-{1,2,3}.mu` & `nflv-fueltank-5-endcap-{1,2,3}.mu` | `KSP/Bumped Specular` | `(1,1,1,1)` | `(0.7529, 0.7529, 0.7529, 1)` | **`0.0781`** | Low shininess keeps deep metal waffle skirt & bare alloy manhole satin without wet glare |
| `restock-fueltank-saturn-engine-1.mu` (`restock-fueltank-5-1`) | `KSP/Bumped Specular` | `(1,1,1,1)` | `(0.7529, 0.7529, 0.7529, 1)` | **`0.30`** | Relies on strictly matte Alpha (`46–57/255`) for painted white/black/orange/heatshield zones |
| `restock-multicoupler-25-125-x{2,3,4}.mu` (`caps`/`metal` vs `bw`/`SOFI`) | `KSP/Bumped Specular` | `(1,1,1,1)` | `(0.50, 0.50, 0.50, 1)` | **`0.05` / `0.30`** | Caps & bare-metal variants use `0.05`; painted B&W & SOFI variants use `0.30` |
| `nflv-cluster-mount-{lower-5-1..4,upper-5-1..3}.mu` (`nflv-clusters-{1,2}`) | `KSP/Bumped Specular` | `(1,1,1,1)` | `(0.7529, 0.7529, 0.7529, 1)` | **`0.30`** | Exact match to ReStock tanks & `ALR v2` (`_SpecColor 0.7529`, `_Shininess 0.28–0.30`)! |
| `nflv-cluster-mount-upper-5-2.mu` (`nflv-clusters-2-fwoily`) | `KSP/Bumped Specular (Mapped)` | — | `_SpecTint = 0.10` | **`0.70`** | Reflective Vulkan gold MLI dome via `_SpecMap = nflv-clusters-2-s` (foil zone med `167/255`) |
| `nflv-cluster-mount-{lower,upper}-75-{1,2}.mu` (`nflv-clusters-3` / `-4`) | `KSP/Bumped Specular` | `(1,1,1,1)` | `(0.7529, 0.7529, 0.7529, 1)` | **`0.30` / `0.10`** | Heavy lower skirts use `0.30`; upper truss/interstage (`nflv-clusters-4`) drops to `0.10` |

### 2.2 Measured Pixel Stats by Visual Region (sRGB 0–255 / Smoothness Alpha 0–255)
| Source Atlas | Visual Region | Median RGB (`#hex`) | p10–p90 R | Smoothness Med (`p10–p90`) |
|---|---|---|---:|---:|
| `restock-engineplates-1` | Ceramic white outer rim / boattail skin | `(200, 200, 200)` `#c8c8c8` | `194–203` | **`64`** (`62–68`) |
| `restock-engineplates-1` | Dark charcoal recessed louver / heatshield panel | `(43, 44, 43)` `#2b2c2b` | `41–46` | **`63`** (`55–67`) |
| `restock-engineplates-1` | Dark curved engine-bay underside baseplate | `(90, 89, 90)` `#5a595a` | `84–90` | **`63`** (`57–65`) |
| `restock-engineplates-1` | Mid-gunmetal structural divider rib & pocket | `(93, 94, 93)` `#5d5e5d` | `84–107` | **`144`** (`129–154`) |
| `restock-engineplates-1` | Mid-gunmetal ribbed waffle grid | `(76, 77, 76)` `#4c4d4c` | `57–107` | **`146`** (`107–168`) |
| `restock-engineplates-1` | Light brushed metal inner ring / truss bar | `(126, 126, 126)` `#7e7e7e` | `123–142` | **`179`** (`174–197`) |
| `restock-engineplates-1` | Bare metal boattail skin variant (`_Shininess 0.05`) | `(104, 103, 104)` `#686768` | `101–107` | **`205`** (`192–207`) |
| `restock-engineplates-1` | SOFI orange outer rim / boattail skin | `(159, 95, 49)` `#9f5f31` | `153–170` | **`82`** (`65–98`) |
| `restock-fueltank-375-2` | SOFI orange aft tank dome (`2.5 m / 3.75 m` gore) | `(183, 103, 46)` `#b7672e` | `165–192` | **`53`** (`46–59`) |
| `restock-fueltank-375-2` | Dark charcoal inner baffle wall | `(66, 65, 66)` `#424142` | `60–71` | **`140`** (`138–142`) |
| `restock-fueltank-375-2` | Mid-gunmetal structural rib / flange panel | `(82, 81, 82)` `#525152` | `76–87` | **`140`** (`138–142`) |
| `restock-fueltank-5-endcap-1` | SOFI orange `5 m` cryogenic aft dome (clean gore) | `(150, 83, 38)` `#965326` | `120–159` | **`64`** (`53–70`) |
| `restock-fueltank-5-endcap-1` | Bare alloy polar manhole / central manifold plate | `(123, 122, 123)` `#7b7a7b` | `112–134` | **`150`** (`141–158`) |
| `restock-fueltank-5-endcap-1` | Gunmetal arched radial rib w/ lightening holes | `(115, 113, 115)` `#737173` | `109–134` | **`144`** (`140–154`) |
| `restock-fueltank-5-endcap-1` | Dark charcoal waffle-grid interior skirt panels | `(60, 60, 60)` `#3c3c3c` | `43–74` | **`144`** (`103–147`) |
| `restock-fueltank-5-endcap-1` | Dark gunmetal manifold feedline / base ring | `(49, 49, 49)` `#313131` | `24–84` | **`54`** (`48–79`) |
| `restock-fueltank-5-1` | Ceramic white `5 m` Saturn V skin | `(195, 195, 195)` `#c3c3c3` | `192–198` | **`47`** (`45–48`) |
| `restock-fueltank-5-1` | Matte black Saturn V roll fairing | `(51, 51, 51)` `#333333` | `49–54` | **`46`** (`45–48`) |
| `restock-fueltank-5-1` | Dark slate Saturn V aft heatshield deck | `(73, 77, 73)` `#494d49` | `68–115` | **`46`** (`44–151`) |
| `nflv-clusters-1` | Ceramic white outer boattail / fairing | `(195, 196, 195)` `#c3c4c3` | `194–198` | **`45`** (`44–46`) |
| `nflv-clusters-1` | Dark charcoal upper/lower trim band | `(44, 44, 44)` `#2c2c2c` | `41–44` | **`43`** (`42–44`) |
| `nflv-clusters-1` | Tiled thermal heatshield baseplate (curved slate) | `(98, 97, 98)` `#626162` | `90–101` | **`151`** (`136–157`) |
| `nflv-clusters-1` | Dark charcoal waffle-ribbed thrust bay wall | `(35, 36, 35)` `#232423` | `24–49` | **`147`** (`129–157`) |
| `nflv-clusters-1` | Mid-gunmetal radial gusset / thrust panel | `(107, 109, 107)` `#6b6d6b` | `99–112` | **`146`** (`146–147`) |
| `nflv-clusters-2` | Ceramic white corrugated interstage | `(192, 191, 192)` `#c0bfc0` | `189–198` | **`45`** (`43–47`) |
| `nflv-clusters-2` | Matte charcoal black interstage / boxed rib | `(49, 48, 49)` `#313031` | `46–49` | **`47–48`** (`44–49`) |
| `nflv-clusters-2` | Mid-gunmetal `S-II` conical thrust sector | `(84, 85, 84)` `#545554` | `74–96` | **`153`** (`146–159`) |
| `nflv-clusters-2` | Gold MLI foil blanket (`Vulkan`, `_SpecMap` `167`) | `(126, 93, 33)` `#7e5d21` | `95–132` | **`83`** (`_SpecMap 167`) |
| `nflv-clusters-3` | Dark waffle-grid thrust plate cavity (`7.5 m`) | `(60, 60, 60)` `#3c3c3c` | `46–82` | **`104`** (`76–203`) |
| `nflv-clusters-3` | Mid-gunmetal curved thrust deck / baffle (`7.5 m`) | `(74, 73, 74)` `#4a494a` | `54–82` | **`147`** (`144–153`) |
| `nflv-clusters-4` | Dark charcoal truss / interstage (`_Shininess 0.10`) | `(43, 42, 43)` `#2b2a2b` | `32–51` | **`39`** (`28–53`) |
| `nflv-clusters-4` | Mid-gunmetal thrust ring / conical plate (`7.5 m`) | `(90, 90, 90)` `#5a5a5a` | `57–99` | **`149`** (`139–153`) |

### 2.3 Normal Relief Density & ALR v2 Engine-Bay Material Calibration
- **Normal Map Density:** Live mount atlases keep flat areas strictly neutral `(128, 128, 255)` with bold crisp relief exclusively on panel grooves, waffle ribs, corrugated flutes, and circular rivet/bolt rings:
  - `restock-engineplates-1-n`: `11.55%` non-neutral (`>3`), `R p1–p99 = [83, 172]`, `G p1–p99 = [81, 178]`
  - `restock-fueltank-5-endcap-1-n`: `6.80%` non-neutral, `R p1–p99 = [89, 158]`, `G p1–p99 = [92, 162]`
  - `nflv-clusters-1-n` / `2-n`: `5.44%` / `7.26%` non-neutral, `R p1–p99 = [94, 159..162]`, `G p1–p99 = [60..87, 168..195]`
- **ALR v2 Engine-Bay Smoothness & Contrast Law (on shared `KSP/Bumped Specular`, `_SpecColor = 0.7529`, `_Shininess = 0.28–0.30`):**
  1. **Outer Ceramic Rim & Tank Skin:** `RGB [192–200]`, Smoothness **`44–54`** (matte paint; matches `nflv-clusters-1/2` `45` & `restock-fueltank-5-1` `47`).
  2. **Dark Thermal Heatshield / Recessed Baseplate:** `RGB [43–58]` (or dark slate `[66–82]` for tiled TPS), Smoothness **`44–65`** — MUST stay matte/satin-low so the recessed cavity reads as heat-soaked thermal shielding, NOT glossy black plastic!
  3. **Gunmetal Thrust Frame, Octaweb Blast Dividers & Gimbal-Well Bosses:** `RGB [84–112]`, Smoothness **`125–150`** (`nflv-clusters-1/2` & `restock-engineplates-1` hit `144–153` on machined frames, dropping to `45–65` inside recessed grooves/AO pockets for sharp specular edge pop!).
  4. **Machined Bare-Alloy Bolt Rings / Polar Manhole / Gimbal Flanges:** `RGB [120–145]`, Smoothness **`145–170`** (narrow accent rings only).
  5. **Optional Exposed Cryogenic Dome Accent (Tank-Endcap Motif):** Desaturated aerospace SOFI orange `RGB [150–175, 83–98, 38–46]`, Smoothness **`53–64`**, OR dark charcoal/metallic dome on `MatteThermal` / `SlateGunmetal` finishes so finish variants stay coherent.
  6. **Color-Coded Micro-Plumbing / Umbilical Accents (Optional, 1–2% area):** Muted oxide red / hydraulic olive-green / warm yellow lines (`nflv-clusters-2` motif) tucked inside gimbal bays or bulkhead perimeter ports.

---

## 3. Measured Geometry, Recess Depths & Engine Node Bolt Circles by Tier

All coordinates are in **Unity LH (`+Y` = up/nose, `-Y` = down/aft, `XZ` = radial)** with `.mu` root transforms reset to identity (KSP `PartLoader` convention). Notice `ReStock/PatchesMH/Coupling/restock-mh-engineplates.cfg` mounts `EP-25/37/50` at `MODEL position = 0,0,0` with MH `node_stack_top = 0.20 / 0.30 / 0.40 m`, while `ReStockPlus` shifts `MODEL position = 0,-0.05,0` with `node_stack_top = 0.15 / 0.25 / 0.35 m` (engine attach plane is always `Y = 0` in `.mu` space).

### 3.1 ReStock Engine Plates (`EP-25`, `EP-37`, `EP-50`)
| Part / Model | Outer Ø (`R`) | Flat Plate H (`Y`) | Boattail Drop (`Y_min`) | Boattail Bottom Ø | Recess Face Ø (`R_in`) | Rim Wall Thick | Engine Boss Drop (`N1..N9`) | Active Tris (Boattail+N) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **`EP-25`** (`restock-engineplate-25-1.mu`) | `2.500 m` (`1.250`) | `0.258 m` (`0..+0.258`) | **`-0.522 m`** (`H=0.781`) | `2.500 m` (straight) | `2.315 m` (`1.157`) | `93 mm` | `-0.041 m` | `744–985` |
| **`EP-37`** (`restock-engineplate-375-1.mu`) | `3.750 m` (`1.875`) | `0.350 m` (`-0.023..+0.327`) | **`-0.726 m`** (`H=1.054`) | `3.750 m` (straight) | `3.463 m` (`1.731`) | `144 mm` | `-0.041 m` | `770–1,002` |
| **`EP-50`** (`restock-engineplate-5-1.mu`) | `5.000 m` (`2.500`) | `0.428 m` (`0..+0.428`) | **`-0.790 m`** (`H=1.218`) | `4.610 m` (tapered `R=2.305`) | `4.740 m` (`2.370`) | `130 mm` | `-0.066` / `-0.088 m` | `1,536–1,812` |

- **Exact Scaling Invariant of ReStock Engine Plate Bolt Circles (`N1`..`N9` at `Y = 0.0`):**
  Every `EP` cluster scales strictly proportionally (`1.0×` / `1.5×` / `2.0×`) with tank radius `R`:
  | Pattern | Count | Normalized `R_node / R` | `EP-25` (`R=1.25`) | `EP-37` (`R=1.875`) | `EP-50` (`R=2.50`) | Central Ring OD (`N1`/`N5`/`N9`) |
  |---|---:|---:|---:|---:|---:|---|
  | `N1` (Single) | `1` | `0.000 R` | `0.000 m` | `0.000 m` | `0.000 m` | `1.25 / 1.25 / 1.95 m` (`R_ring = 0.625 / 0.625 / 0.973 m`) |
  | `N2` (Double) | `2` | **`0.500 R`** | `0.625 m` | `0.938 m` | `1.250 m` | `0° / 180°` |
  | `N3` (Triple) | `3` | **`0.525 R`** | `0.656 m` | `0.984 m` | `1.312 m` | `-90°, 30°, 150°` |
  | `N4` (Quad) | `4` | **`0.570 R`** | `0.713 m` | `1.069 m` | `1.425 m` | `±45°, ±135°` |
  | `N5` (`4×1`) | `5` | **`0.634 R`** | `0.792 m` | `1.188 m` | `1.584 m` | Center + `±45°, ±135°` |
  | `N7` (`6×1`) | `7` | **`0.653 R`** | `0.817 m` | `1.225 m` | `1.633 m` | Center + `±30°, ±90°, ±150°` |
  | `N9` (`8×1` Octaweb) | `9` | **`0.711 R`** | `0.889 m` | `1.333 m` | `1.778 m` | Center + `0°, ±45°, ±90°, ±135°, 180°` |
- **2.5 m Stock/ReStock Multicouplers (`TVR-200L/300L/400L`, `H = 0.750 m`):** `2x` `R = 0.625 m` (flush `D = 2.50 m`); `3x` `R = 0.725 m` (flares to `D = 2.70 m`); `4x` `R = 0.884 m` (flares to `D = 3.018 m`). Any `2.5 m` flush-diameter cluster (`D <= 2.50 m`) MUST keep `3x`/`4x` nodes inboard of `0.60–0.71 m` (fitting compact `1.25 m` or `0.625 m` bells without rim overhang).

### 3.2 ReStock & NFLV Aft Tank Domes (Endcaps)
| Model | Outer Ø | Total H | Dome / Skirt Recess Depth | Tris | Structural & Visual Profile |
|---|---:|---:|---:|---:|---|
| `restock-endcap-fueltank-25-orange.mu` | `2.475 m` | `0.179 m` | **`0.139 m`** (`Y = -0.139..+0.040`) | `264` | Shallow 8-gore SOFI orange convex dome inside beveled gunmetal flange collar |
| `restock-endcap-fueltank-375-orange.mu` (`& nflv-375`) | `3.728 m` | `0.298 m` | **`0.275 m`** (`Y = -0.275..+0.022`) | `384` | Shallow 8-gore SOFI orange dome + circular polar plate + stepped gunmetal rim |
| `restock-endcap-5-1.mu` (`& nflv-5-endcap-1`) | `4.990 m` | `1.704 m` | **`1.676 m`** (`Y = -1.676..+0.027`) | `4,508` | Deep hemispherical SOFI dome + waffle-ribbed dark cylindrical skirt + riveted alloy polar manhole (`R ≈ 0.42 m`) + 4 sensor plugs + 2 curved propellant feedlines |
| `restock-endcap-5-2.mu` (`& nflv-5-endcap-2`) | `4.990 m` | `0.879 m` | **`0.852 m`** (`Y = -0.852..+0.027`) | `3,820` | Compact inverted/toroidal-recess SOFI dome (`Y_ctr = -0.521`, ridge `-0.025` at `R ≈ 1.45 m`) inside shallow waffle skirt (used on `S4-64`, `NR-L2`, `Saturn V` top) |
| `restock-endcap-5-3.mu` (`& nflv-5-endcap-3`) | `5.000 m` | `0.750 m` | **`0.723 m`** (`Y = -0.723..+0.027`) | `3,840` | Ultra-compact `5 m` endcap dome (used on `S3-S4` adapter & `NR-L1 Energia` top) |

### 3.3 NFLV Heavy Cluster Mounts (`5 m` & `7.5 m`) & ReStock Saturn V
| Part / Model (Inspiration) | Outer Ø (Max Ø) | Total H (`Y`) | Engine Plane `Y_eng` | Skirt Drop Below `Y_eng` | Bolt Circle Radii `R_node` (`R/R_tank`) | Active Tris | Architecture & Motif |
|---|---:|---:|---:|---:|---|---:|---|
| **`Size4_EngineAdapter_01`** (`restock-fueltank-saturn-engine-1`, Saturn V) | `5.00 m` (`7.21 m` pods) | `3.154 m` (`-1.90..+1.25`) | `-1.300` | `0.604 m` (pods) | `0.00` + `2/3/4/6×` at **`2.500 m`** (`1.00 R`) | `1,806–4,692` | Fluted B&W 5 m barrel + 4 conical outboard engine fairings + flat diamond-tiled dark heatshield |
| **`NR-L1`** (`nflv-cluster-mount-lower-5-1`, Energia) | `5.04 m` | `2.245 m` (`-1.63..+0.62`) | `-1.004` (`1x`: `-1.39`) | `0.624 m` | `1×` `0.00`; `2/3/4/6×` at **`1.388 m`** (`0.555 R`) | `1,008–2,466` | 6 bulbous ceramic-white/black podded nacelles around recessed dark core; deep cylindrical engine cups |
| **`NR-L2`** (`nflv-cluster-mount-lower-5-2`, SLS) | `5.15 m` | `2.794 m` (`-1.51..+1.28`) | `-0.688` | `0.822 m` | `2/3/4×` at **`1.556–1.561 m`** (`0.622 R`) | `2,760–3,256` | Chunky boattail (`6,400` LFO) + curved-tile slate heatshield baseplate + 4 deep recessed `1.875 m` engine wells |
| **`NR-L3`** (`nflv-cluster-mount-lower-5-3`, New Glenn) | `5.00 m` (`6.16 m` flare) | `2.992 m` (`-1.52..+1.47`) | `+0.939` | **`2.460 m`** | `0.00` + `2/3/4/6×` at **`1.660 m`** (`0.664 R`) | `3,666–5,010` | Deep flared booster skirt + waffle-ribbed dark bay walls + clean flat plate w/ center ring & 6 dark wells |
| **`NR-L4`** (`nflv-cluster-mount-lower-5-4`, Superheavy) | `5.00 m` (`5.71 m` chines) | `1.905 m` (`-1.16..+0.74`) | `+0.342` | **`1.505 m`** | `0.00` + `6×` **`1.143 m`** (`0.457 R`) + `12×` **`1.930 m`** (`0.772 R`) | `6,298` | 6-chined skirt + concentric double-ring flat thermal plate (`1+6+12 = 19` engines) + waffle inner skirt |
| **`NR-U1`** (`nflv-cluster-mount-upper-5-1`, Starship) | `5.00 m` | `2.472 m` (`-1.12..+1.36`) | `+0.847` / `+0.403` | **`1.52–1.96 m`** | Outer `12×` **`1.384 m`** (`0.554 R`), Inner `6×` **`0.630 m`** (`0.252 R`) | `4,920–7,140` | Deep flush cylindrical skirt + 2-tier stepped thrust cone (raised outer ring + lowered inner puck) |
| **`NR-U2`** (`nflv-cluster-mount-upper-5-2`, Vulkan) | `5.00 m` | `1.035 m` (`-0.77..+0.62`) | `-0.743` / `-0.461` | `0.032 m` | Center `0.00` + `2/4/8×` at **`1.224 m`** (`0.490 R`) | `14,040–18,616` | Gold-MLI-wrapped toroidal cryogenic tank + 8 bolted structural strap gussets + 8 engine collars |
| **`NR-U3`** (`nflv-cluster-mount-upper-5-3`, S-II) | `5.00 m` (`3.84 m` cone) | `1.105 m` (`-0.62..+0.49`) | `-0.578` | `0.039 m` | Center `0.00` + `4/6×` at **`1.429 m`** (`0.572 R`) | `3,888–10,668` | Fluted radially-ribbed conical thrust frame + 7 deeply stepped gimbal-well engine cups + perimeter umbilical boxes |
| **`ER-L1`** (`nflv-cluster-mount-lower-75-1`, 7.5 m ITS) | `7.50 m` (`8.50 m` fins) | `2.823 m` | `-2.225` | **`2.350 m`** | `0.00` + `6×` `1.430 m` (`0.381 R`) + `12×` `2.950 m` (`0.787 R`) | `9,628` | Deep recessed skirt + dual-ring `1+6+12` thermal deck + waffle cavities |
| **`ER-L2`** (`nflv-cluster-mount-lower-75-2`, 7.5 m 7-Pod) | `7.50 m` (`7.67 m`) | `1.774 m` | `+0.160` | `1.123 m` | `0.00` + `6/4/3/2×` at `2.360 m` (`0.629 R`) | `4,572–9,532` | Sculpted 7-well recessed engine deck with radial gussets |
| **`ER-U2`** (`nflv-cluster-mount-upper-75-2`, 7.5 m EDS) | `7.50 m` | `1.529 m` | `-0.568` / `-0.136` | `0.603 m` | `0.00` + `4×` `1.381 m` (`0.368 R`) + `8×` `2.323 m` (`0.619 R`) | `12,190–19,382` | Open truss + concentric structural thrust rings exposing upper dome |

### 3.4 Current `ALR-25` / `ALR-37` / `ALR-50` Aft Bay Baseline vs Live Benchmarks
| ALR Part | Outer Ø (`R`) | Inner Bay `R_bulk` | Current Recess Depth | Current Mount Patterns (`R_node`, `R/R_tank`) | Diagnosed Current Weaknesses |
|---|---:|---:|---:|---|---|
| **`ALR-25`** (`2.50 m`) | `2.500 m` (`1.250`) | `1.150 m` (`keepout 1.100`) | `25 mm` (`Z_bot=-1.000`, `Z_bulk=-0.975`, nodes `-0.994`) | `1x` (`0.00`), `2x` (`0.565`, `0.452 R`), `3x` (`0.605`, `0.484 R`), `4x` (`0.665`, `0.532 R`) | Flat slab + thin 19 mm rings & flat 12 mm ribs; lacks lander aft-dome depth, gimbal-well pockets, and feedline/manifold character |
| **`ALR-37`** (`3.75 m`) | `3.750 m` (`1.875`) | `1.750 m` | `100 mm` (`Z_bot=0.000`, `Z_bulk=+0.100`, nodes `-1.650` vs `-1.725` rim = `75 mm`) | `1x` (`0.00`), `3x` (`0.930`, `0.496 R`), `4x` (`1.020`, `0.544 R`), `5x` (`1.160`, `0.619 R`), `7x` (`1.160`, `0.619 R`) | **CRITICAL BUG:** `AftBulkhead` is a single-sided revolved disc with **inverted `+Z` (upward) normal** — invisible from below in KSP backface culling! Plus thin 25 mm V-rings & only 4 fixed ribs regardless of pattern |
| **`ALR-50`** (`5.00 m`) | `5.000 m` (`2.500`) | `2.430 m` (skirt `H=1.36 m`) | `76 mm` (`Z_aft=-2.465`, `Z_bulk=-2.389`, nodes `-2.389`) | `1x` (`0.00`), `4x` (`1.35`, `0.540 R`), `5x` (`1.55`, `0.620 R`), `7x` (`1.50`, `0.600 R`), `9x` (`1.72`, `0.688 R`), `13x` (`1.10/1.90`, `0.440/0.760 R`) | Shallow flat disc + 22 mm V-rings with zero Octaweb blast-divider webs, zero waffle-ribbed skirt interior, zero thermal tile/gimbal-well relief |

---

## 4. Structural Visual Motifs & Role-Driven Design Vocabulary per Tier

Synthesized directly from `live_restock_mounts_underside.png` and `live_nflv_mounts_underside.png`:

### 4.1 `2.5 m` Tier (`ALR-25 'Insight'` — Lander-Focused)
- **Reference Anchors:** ReStock `EP-25` Flat/Boattail + ReStock `2.5 m` Tank Endcap Dome + `TVR` Multicoupler endcaps.
- **Silhouette & Depth:** Compact recessed aft well (`~60–110 mm` deep inside `R_BULKHEAD = 1.150 m`, respecting the `0.857 m` leg bay floor & `1.135 m` bottom rim strut notches).
- **Signature Motifs:**
  - **Shallow Exposed Cryogenic / Thermal Bulkhead Center:** Subtle convex dome or dished central manifold hub (`restock-endcap-fueltank-25-orange` / `EP-25` center ring) rather than a dead flat disc — gives immediate visual identity as an integrated lander aft tank.
  - **Pattern-Matched Radial Divider Webs (`EP-25` motif):** Clean gunmetal cruciform (`+` on `4x`), Y-trispoke (`3x`), spine (`2x`), or 8-spoke radial gussets (`1x`) with beveled lightening cutouts separating engine bays.
  - **Stepped Gimbal-Well Bosses:** Chunky double-stepped machined gunmetal engine mount rings (`~30–45 mm` relief depth) with recessed dark inner throat, bolted outer collar flange, and compact radial propellant feedline/manifold stubs connecting the center sump to each boss.
  - **Matte Dark Thermal Deck Panels:** Dark charcoal (`RGB 43–58`, Smoothness `48–62`) recessed bays between gunmetal webs so engine bells frame against high-contrast dark cavities.

### 4.2 `3.75 m` Tier (`ALR-37 'Intrepid'` — Hybrid Lander / Heavy Booster)
- **Reference Anchors:** ReStock `EP-37` Boattail (`N5`/`N7`) + ReStock `3.75 m` Endcap & Skeletal Adapter + NFLV `NR-U3 S-II` stepped gimbal wells.
- **Silhouette & Depth:** Purposeful recessed thrust bay (`~120–220 mm` cavity depth inside the armored `0.870 m` wrap-collar, `R_BULKHEAD = 1.750 m`) so the collar acts as a true structural engine skirt.
- **Signature Motifs:**
  - **Waffle-Ribbed Inner Collar Wall (`EP-37` Boattail / `restock-endcap-5-1` motif):** Vertical structural stringers + circumferential ring rib lining the exposed inner skirt wall between the bulkhead and bottom rim (`Z ∈ [0, Z_bulk]`).
  - **Compartmentalized Thrust-Structure Webs (`EP-37` N5/N7 + `S-II` motif):** Pattern-specific heavy radial shear webs (`35–55 mm` proud) linking a bold **central circular thrust ring** (`R_ring ≈ 0.56–0.65 m` on `5x`/`7x`, `1.20 m` on `1x`) out to the collar rim, cleanly isolating each engine bay.
  - **Deep Stepped Gimbal Cups (`NR-U3` / `NR-L2` motif):** Machined dual-flange circular mount collars with dark recessed inner gimbal wells (`~50–70 mm` deep), perimeter bolt rings, and crisp radial thrust-transfer gussets into the adjacent bulkhead webs.
  - **Thermal Baseplate + Auxiliary Hardware:** Matte dark-slate segmented thermal shield plates between webs, plus subtle polar manifold cap / cross-feed pipes on non-center-engine patterns (`3x`, `4x`).

### 4.3 `5.0 m` Tier (`ALR-50 'Altair'` — Heavy Reusable Booster / Octaweb)
- **Reference Anchors:** ReStock `EP-50` Boattail (`N9`) + NFLV `NR-L2 SLS` (tiled thermal deck & deep recessed wells), `NR-L3 New Glenn` (deep waffle-ribbed booster skirt), `NR-L4 Superheavy` (concentric dual-ring thrust plate), `NR-U3 S-II` (ribbed gimbal cups), and `restock-endcap-5-1` (cryogenic dome + radial ribs + plumbing).
- **Silhouette & Depth:** True heavy-booster aft engine bay recessed **`~180–320 mm`** (or deeper skirt lip clearance inside the `1.360 m` charcoal booster skirt, `R_SKIRT_INNER = 2.430 m`, clearing the `Z_HINGE` bay backs at `BAY_BACK_X = 2.200 m`).
- **Signature Motifs:**
  - **True Octaweb Compartmentalized Thrust Structure (`EP-50` N9 + Falcon 9 / `NR-L3` motif):** On `9x` (`1+8`), `7x` (`1+6`), `5x` (`1+4`), and `4x` patterns, heavy **I-section / chamfered radial blast-baffle bulkheads (`60–110 mm` deep)** radiating from a massive **central circular engine-bay ring** (`R_ring ≈ 0.85–0.98 m` on `9x`, matching `EP-50` `0.902–0.973 m`) out to the perimeter skirt ring — visibly protecting adjacent engines during booster reentry & landing burns!
  - **Waffle-Grid Inner Booster Skirt Wall (`restock-endcap-5-1` / `NR-L3` / `NR-U1` motif):** Deeply recessed dark-charcoal interior skirt band (`RGB 35–60`, Smoothness `48–100`) divided by vertical stringer ribs & horizontal stiffening rings around the inner perimeter (`R ≈ 2.30–2.43 m`).
  - **Tiled Dark-Slate Thermal Heatshield Deck (`NR-L2 SLS` / `Saturn V` / `nflv-clusters-1` motif):** Matte segmented/tiled dark-charcoal/slate TPS panels (`RGB 48–75`, Smoothness `45–65`) filling each engine compartment floor — reads authentically as a reusable booster base heatshield at both pad and orbital camera distances.
  - **Heavy Stepped Gimbal-Well Bosses & Dual-Ring Collar (`NR-L4` / `NR-U3` motif):** Bold chamfered gunmetal mount rings (`50–80 mm` proud with recessed dark throat & perimeter bolts) on every active node (`1x`, `4x`, `5x`, `7x`, `9x`, `13x`), with concentric connecting ring webs on `13x` (`R = 1.10 m` inner ring + `1.90 m` outer ring, matching `NR-L4`'s `1.143 / 1.930 m`).
  - **Central Cryogenic Dome / Sump Detail on Centerless Patterns (`4x`) & `1x`:** Exposed ribbed dome boss with riveted manhole plate & radial feedlines (`restock-endcap-5-1` motif) when the center node is unoccupied, or heavy central thrust cone collar on `1x` (`2.50 m` / `3.75 m` / `5.0 m` sustainer engines).

---

## 5. Mandatory CAD, Normal & `.cfg` Invariants for the Redesign

1. **Downward `-Z` Bulkhead & Mount Normal Assertion (Fixes `ALR-37` Bug Permanently):**
   - In Blender (`+Z` up -> Unity `+Y` up), **every visible underside face** of `AftBulkhead`, `EngineBulkhead`, thermal baseplates, divider-rib bottom caps, and engine mount boss faces **MUST have outward face normal `n.z < -0.5` (pointing strictly `-Z` / aft)** — or be built as watertight closed solids with outward-recalculated normals (`bmesh.ops.recalc_face_normals`).
   - Add an explicit automated assertion in `test_kinematics.py` (or export verification) across **`ALR-25`, `ALR-37`, and `ALR-50`** verifying that the majority of lowest-Z faces on every bulkhead and `MountPlate_*` mesh have `normal.z < -0.5` and zero single-sided aft discs face `+Z`.
2. **Zero-Underscore `B9PartSwitch` Engine Node IDs (Preserved):**
   - KSP `node_stack_<id>` parses everything after `node_stack_` as `<id>`, and `B9PartSwitch` `node = <id>` breaks if `<id>` contains underscores in some edge cases; keep existing zero-underscore IDs (`node_stack_eng1a`, `eng4a`..`eng9i`, etc.) and explicit `stackSymmetry` per `engineMount` subtype.
3. **Engine Attach Plane & Recess Clearance:**
   - Place `node_stack_eng*` flush with the **bottom face of each engine mount boss** (not floating in midair below a recessed bulkhead and not buried deep inside a pocket where stock/ReStock engine butts clip the divider webs). Verify minimum inter-node center-to-center spacing against target engine bell ODs and keep outer engine butts inside `R_BULKHEAD` (`1.10 m` on `ALR-25`, `1.75 m` on `ALR-37`, `2.38 m` on `ALR-50` clearing hinge bays!).
4. **Tri-Count Budget (Benchmarked to Live ReStock & NFLV):**
   - Live ReStock `EP-25/37/50` active underside (`Boattail + N9`) = `744–1,812` tris; live NFLV `NR-L1..L4` = `2,466–6,298` tris; `restock-endcap-5-1` = `4,508` tris.
   - Keep each redesigned `ALR` engine mount pattern (`Bulkhead + MountPlate_<N>`) within **`~1,200–3,500` active tris** (`ALR-25` `~1.0–1.8k`, `ALR-37` `~1.5–2.5k`, `ALR-50` `~2.0–3.5k`), using baked normal/AO relief for micro-rivets, waffle subdivisions, and TPS tile grooves rather than modeling thousands of micro-bevels.
