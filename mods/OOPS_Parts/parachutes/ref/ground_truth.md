# Parachute Reboot Ground-Truth Reference (Verified Against Live KSP / ReStock / B9PartSwitch / Assembly-CSharp)

All values below were measured directly from live KSP `1.12.5` binaries (`GameData/ReStock/Assets/`, `B9PartSwitch.dll`, `Assembly-CSharp.dll`), Blender `4.2.9` + `io_object_mu`, and live flight test screenshots (`20261223200608_1.jpg`, `20261223201831_1.jpg`). Treat every number here as authoritative.

---

## 1. Live ReStock Reference Assets (in `mods/OOPS_Parts/parachutes/ref/`)
Inspect these PNGs directly via `Read` (native vision) before designing geometry, UV layouts, or textures:
- `restock-parachutes-1-rgb.png` — Live ReStock parachute housing diffuse (v-flipped, opaque RGB, 1024×1024).
- `restock-parachutes-1-smoothness.png` — Live ReStock parachute smoothness map (alpha channel extracted: matte ~46–58/255 on painted ceramic & stencils, satin-glossy ~135–185/255 with brushed streaks on bare gunmetal/flanges/ribs).
- `restock-parachutes-1-n-rgb.png` — Live ReStock parachute normal map decoded from DXT5nm into standard OpenGL RGB tangent normals (shows crisp beveled panel seams, circular flange bolt dimples, recessed bay ribs, hatch grooves).
- `restock-fueltank-125-1-rgb.png` & `restock-fueltank-125-1-smoothness.png` — Live ReStock 1.25m tank diffuse & smoothness (`FL-T400` parity reference).
- `restock-parachutes-canopy-1.png` — Live ReStock canopy texture.

### Live ReStock `.mu` Shader & Color Calibration (Measured)
- **Shader:** `KSP/Bumped Specular`
  - `_Color`: `(1.0, 1.0, 1.0, 1.0)`
  - `_SpecColor`: `(0.7529, 0.7529, 0.7529, 1.0)` (exact match to ReStock!)
  - `_Shininess`: `0.30` on housing, `0.315` on canopy (old PRS used `0.58` -> too plastic/glossy!)
- **Measured ReStock Albedo & Smoothness Targets (sRGB 0–255 / Alpha 0–255):**
  - **ReStock Warm-Neutral Ceramic Off-White:** `RGB = [189–197, 190–198, 189–197]` (`~#bec0bf`–`#c5c6c5`, NOT chalky `228`!). Smoothness Alpha = **`46–56/255`** (matches `af50_restock_clean_DIFF.png` `[194,195,194]` Alpha `48/255` and `restock-fueltank-125-1` `[191,190,189]` Alpha `46/255`).
  - **ReStock Gunmetal / Dark Flanges / Recessed Bay Walls:** `RGB = [78–118, 82–122, 86–128]`, Smoothness Alpha = **`125–165/255`** with subtle brushed metal streaks and bright edge highlights (`~185/255`).
  - **Role Accent Colors (ReStock desaturated aerospace enamel, lightly scuffed along panel edges, matte Smoothness `48–58/255`):**
    - **Main (Blue):** ReStock dusty cobalt / slate-blue (`RGB ~[58–74, 102–126, 152–176]`, matching `MK 2-R` / `MK16-XL` blue in `restock-parachutes-1-rgb.png`).
    - **Drogue (Orange):** ReStock burnt safety-orange (`RGB ~[198–214, 102–118, 42–56]`, matching `MK12-R` / `MK 25` orange in `restock-parachutes-1-rgb.png`).
    - **Drag (Yellow / Black Hazard):** Aerospace warning amber-yellow (`RGB ~[214–226, 166–180, 36–48]`) paired with crisp matte charcoal (`RGB ~[38, 42, 46]`) diagonal hazard chevron stripes.
  - **Dark Thermal Finish:** Matte sintered charcoal TPS (`RGB ~[46–56, 50–60, 56–66]`, Smoothness `28–42/255`) + blackened Ti-6Al-4V hardware (`Smoothness 70–95/255`).
  - **Bare Metal Finish:** Brushed 7075-T6 aluminum (`RGB ~[164–182, 170–188, 176–194]`, Smoothness `120–150/255`).
- **Normal Map Encoding (Verified working on `AF-50` & `RHF`):**
  - Export `_NRM.png` as standard 8-bit RGB OpenGL `+Y` tangent-space normal (`neutral = (128, 128, 255)`, crisp strong relief `R/G` spanning `~25–230` at panel grooves/rivets/bevels) and mark `t_bump.type = True` in `io_object_mu` (KSP `GameDatabase` automatically converts `type=1` PNG normal maps to DXT5nm on load).
- **Live ReStock `.mu` Paths for Side-by-Side Cycles Parity Render (via `io_object_mu.import_mu(coll, path, False, False)`):**
  - `/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData/ReStock/Assets/Utility/restock-parachute-radial-1.mu`
  - `/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData/ReStock/Assets/Utility/restock-parachute-drogue-radial-1.mu`
  - `/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData/ReStock/Assets/Utility/restock-parachute-125-1.mu`
  - `/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData/ReStock/Assets/FuelTank/restock-fueltank-125-2.mu`
  - Note: Load `restock-parachutes-1.dds` / `restock-fueltank-125-1.dds` directly or use the `ref/*.png` files (with `flip_v=False` matching `mods/OOPS_Parts/mk3_lander/render_phase2.py`!).

---

## 2. Exact Verified Coordinate Axes & Bug Root Causes

### 2.1 Radial Attach Side (100% Proven via `io_object_mu` Import of `restock-parachute-radial-1.mu`)
- Stock `parachuteMk2-R.cfg` & `parachuteMk12-R.cfg`: `node_attach = 0.0, 0.0, 0.0, 0.0, 0.0, -1.0`.
- Live `restock-parachute-radial-1.mu` imported into Blender (relative to root):
  - `RadialChuteBase`: `X = [-0.235, +0.232]`, **`Y = [-0.0946, +0.0454]`**, `Z = [-0.390, +0.392]`
  - `RadialChuteCap`: `X = [-0.198, +0.196]`, **`Y = [-0.1222, -0.0560]`**, `Z = [-0.303, +0.306]`
- **LAW (Blender -> `io_object_mu` -> Unity `(X, Z, Y)`):**
  - **Blender `-Y` -> Unity `-Z` = OUTWARD** (doors, bay opening, curved shell dome, LED lens face **Blender `-Y`**, `Y < 0`!).
  - **Blender `+Y` -> Unity `+Z` = INWARD INTO PARENT HULL** (subtle conformal base skirt tucks into `+Y` by `+0.012..+0.022 m` so pod hugs curved tanks with zero floating corners!).
  - **Blender `+Z` -> Unity `+Y` = UP / NOSE** (forward tapered nose & sapphire LED at `+Z`).
  - Old PRS had `Y in [0, +depth_m]`, which was **180° backwards**, burying the cartridge inside the tank!
  - Also verify `HatchPivot_L/R` rotation signs in `ModuleOOPSParachuteHousing.cs` when outward is `-Y` (Unity `-Z`): opening `0° -> 105°` MUST swing both doors **OUTWARD toward `-Y` (Unity `-Z`) and laterally away from the bay**, NEVER inward into the bay or parent hull!
  - Also verify `StatusLED` outward normal & `ledLightOffset` for radial (`-Y` outward in Blender -> `-Z` in Unity) vs inline (`+Y` outward in Blender -> `+Z` in Unity) so the point light always sits **OUTSIDE** the sapphire dome (e.g., place `StatusLED` local `+Y` in Blender = outward -> Unity local `+Z` on BOTH radial and inline by orienting `StatusLED` cleanly!).

### 2.2 Inline Riser Exit Side (`PRS-I12` & `PRS-I06`)
- Old `oops-prs-inline-main-125.mu` placed `CanopyRoot` at `(0, 0, 0)` (wafer center) while offsetting `B_RiserBase` to `(0, 0.092, +0.65)`.
- In flight, stock `ModuleParachute.FixedUpdate()` overwrites `CanopyRoot.rotation = Quaternion.LookRotation(...)`, which spins `B_RiserBase` around the wafer center `(0, 0, 0)` to whatever roll angle `LookRotation` picks — placing the riser on the CLOSED OPPOSITE side of the wafer!
- **FIX:** Place **`CanopyRoot`** directly at the **open bay mouth stainless fairlead** (`Blender (0, fairlead_y_m, fairlead_z_m)` -> `Unity (0, fairlead_z_m, fairlead_y_m)`), and start `B_RiserBase` at `(0, 0, 0)` inside `CanopyRoot`! Now no matter how `ModuleParachute` rotates or twists `CanopyRoot`, the riser physically emerges **100% straight out of the actual open bay mouth** and clears `dockingPort2` cleanly (`>= 20 mm` at base, `>= 180 mm` at top)!

### 2.3 Root Cause of VAB Shimmering / Flickering & Flat Look
1. **Coplanar overlapping meshes in old `builder.py`:**
   - Radial `HousingBody` floor box overlapped flanks and end-caps coplanarly at `Y = 0`.
   - Radial `RiserBayInterior` walls were exact coplanar duplicates of `HousingBody`'s inner bay walls (`X = ±bay_half_w_m`, `Z = bay_z_min/max`, `Y = bay_floor_y_m + 0.0005`).
   - Inline orange accent ring sat `0.25 mm` outside `r_out` (guaranteed Z-buffer shimmer in KSP Deferred!).
   - **FIX:** Zero coplanar faces, zero floating thin overlay strips, `>= 2.0 mm` clearance between distinct sub-parts. Paint stripes/panels/rivets/stencils cleanly in baked UV textures (or clean non-overlapping split face loops with dedicated material slots)!
2. **Broken swatch-cube baking & disconnected triangles in old `export_prs_mu.py`:**
   - Old `_bake_housing_atlases` baked 9 flat generic cubes and `_eval_bake_housing_objects` duplicated every single face's vertices (disconnecting ALL shared vertices!) and projected per-face centered UVs onto flat patches -> chaotic MikkTSpace tangents (causing Deferred specular shimmer!), flat shading artifacts, and ZERO actual part AO/seams/rivets/stencils!
   - **FIX:** Give every housing mesh continuous shared vertices (`merge_by_distance` where smooth, clean `EDGE_SPLIT` only on intended hard creases), proper **non-overlapping 2D UV unwraps**, and **bake REAL Cycles AO + crisp ReStock surface detail (panel seams, rivets, bolt circles, recessed access frames, stencils, edge wear) directly onto the actual part UVs**!

### 2.4 Root Causes of Live Flight Collapse Ghost & Drag Chute Bugs (`20261223200608_1.jpg` & `20261223201831_1.jpg`)
1. **`OOPSCanopyCollapseGhost.cs` line 152:** `Quaternion toSky = Quaternion.FromToRotation(axisNorm, _upAxis);` rotated EVERY cut canopy (even horizontal runway drag chutes!) **STRAIGHT UP VERTICALLY TO `_upAxis` (THE SKY)** instead of laying it horizontally onto the terrain!
2. **`OOPSCanopyCollapseGhost.cs` lines 317-345:** `ApplyCollapseBoneDeformation` set `radialSplay = 1.08` (keeping the canopy **108% wide / rigidly inflated!**) and NEVER collapsed `B_CanopySkirt.localPosition` (leaving the pancake canopy hovering `6–8 m` up in the air!).
3. **Premature ghost spawn on low-speed runway cut (`20261223201831_1.jpg`):** Staging drag chutes at `0 m/s` on runway triggered `SEMIDEPLOYED -> CUT` after `~0.05 s` while `B_RiserBase.localScale` was still `~0.08`, spawning a tiny `0.8 m` stubby ghost clipped into Helios 2's tail fins!
4. **Hard lifetime & fade safety:** Ghost stayed for `15.8 s` and depended on `KSP/Alpha/Translucent Specular` (unreliable under `Deferred`).
5. **FIXES REQUIRED:**
   - In `ModuleOOPSParachuteHousing.cs`: Only spawn collapse ghost if canopy actually opened (`_inflation >= 0.25f` AND `_bRiserBase` scale `>= 0.35f` AND `Time.time - _semiDeployTime >= 0.35f`).
   - In `OOPSCanopyCollapseGhost.cs`:
     - Lay canopy axis **HORIZONTALLY** onto the ground/runway (`horizDir = ProjectOnPlane(cutAxisWorld, _upAxis)` fallback `ProjectOnPlane(outwardWorld, _upAxis)` — NEVER `_upAxis`!).
     - Collapse canopy **radially inward** (`1.0 -> 0.26–0.35` deflation) AND fold/slacken riser + skirt bones (`B_RiserMid`, `B_Swivel`, `B_CanopySkirt`) smoothly down so the cloth actually collapses onto the ground/tarmac!
     - Raycast ground height using `canopyCenterWorld` (NOT just pod riser base!) across `(1 << 15) | (1 << 28) | (1 << 19)` + celestial body terrain altitude fallback.
     - Crisp ground rest (`3.5 s`) + smooth shrink-and-opacity fade (`1.5 s`, shrinking cleanly under `Deferred` even if alpha shader doesn't blend) + **UNCONDITIONAL HARD MAX LIFETIME CAP (`9.0 s` -> `Destroy(gameObject)`)** so a ghost can NEVER hang forever in midair or on the pad!
   - **Drag chute dimensions:** Size drag chutes generously so they stream completely behind aircraft tail fins with zero clipping:
     - `PRS-R1` Compact Drag: `riser_len_m = 7.5 m` + `skirt_len_m = 5.0 m` = **`12.5 m`** total, `canopy_radius_m = 2.4 m` (`~4.8 m` cruciform span).
     - `PRS-R2` Heavy Drag (`Helios 2` Mk4 spaceplane): `riser_len_m = 10.5 m` + `skirt_len_m = 6.5 m` = **`17.0 m`** total, `canopy_radius_m = 3.6 m` (`~7.2 m` cruciform span).

---

## 3. Verified Consolidated 4-Part `B9PartSwitch` + `ModuleOOPSParachute` Architecture

Verified directly from `B9PartSwitch.dll` & `Assembly-CSharp.dll` IL:
- `ModuleDataHandlerBasic.Activate()` calls `module.Load(dataNode)` AND fires `BaseEventList.Send("ModuleDataChanged", details)`.
- `DragCube.Area` / `DragCube.Drag` / `DragCube.Depth` are public `float[]` arrays, `DragCubeList.ForceUpdate(true, true, false)` is public, and `ModuleParachute.CalcBaseStats()` is public!
- **Unified `ModuleOOPSParachute : ModuleParachute`** (replaces `ModuleOOPSDragParachute.cs`):
  - `[KSPField] public string roleId = "Main";` (`"Main"` / `"Drogue"` / `"Drag"`)
  - `[KSPField(isPersistant = true)] public string appliedRoleId = "";` — **CRITICAL:** prevents `B9PartSwitch`'s `ActivateOnStartFlight` from clobbering user-tweaked `minAirPressureToOpen` / `deployAltitude` or saved `persistentState` on flight reload! Only reset `minAirPressureToOpen = defaultMinAirPressure` and `deployAltitude = defaultDeployAltitude` when `appliedRoleId != roleId` (i.e. when the user actually switches role in VAB!).
  - `[KSPField] public bool groundOnly = false;` (`PassedAdditionalDeploymentChecks() => !groundOnly || (vessel != null && vessel.LandedOrSplashed)`)
  - `[KSPField] public float defaultMinAirPressure = 0.04f;`, `defaultDeployAltitude = 1000f;`
  - `[KSPField] public float semiDragArea = 20f;`, `semiDragCd = 10.5f;`, `fullDragArea = 56f;`, `fullDragCd = 25f;`
  - `[KSPField] public float roleRiserLength = 12.0f;`, `roleCanopyRadius = 4.2f;`
  - `[KSPEvent(guiActive = false, guiActiveEditor = false)] public void ModuleDataChanged(BaseEventDetails data)` + `OnStart`:
    1. Updates `SEMIDEPLOYED` & `DEPLOYED` `DragCube`s in-place (`Area[0..5]`, `Drag[0..5]`, `Depth[0..5]`), calls `part.DragCubes.ForceUpdate(true, true, false)` and `CalcBaseStats()`.
    2. Updates `Fields["minAirPressureToOpen"].uiControlEditor` / `uiControlFlight` `minValue = clampMinAirPressure` and clamps `minAirPressureToOpen`.
    3. If `appliedRoleId != roleId` (real role switch in VAB), applies `defaultMinAirPressure` & `defaultDeployAltitude` and sets `appliedRoleId = roleId`.
    4. Syncs `ModuleOOPSParachuteHousing` (`isDragChute = groundOnly`, `nominalRiserLength = roleRiserLength`, `nominalCanopyRadius = roleCanopyRadius`).
  - Keep `affectDragCubes = false` on all 3 `ModuleB9PartSwitch` modules so B9 never wipes out our isotropic drag cubes!

### Consolidated 4-Part Roster (Down from 8!)
| Part ID | VAB Title | Housing Geometry | Roles (`parachuteRole` B9) | Base Mass / Cost (+ B9 deltas) |
|---|---|---|---|---|
| `oops-prs-inline-0625` | `PRS-I06 'Zephyr' Inline Parachute (0.625m)` | Slim `0.625 × 0.14 m` inline wafer (solid core) | **Main (Blue)** / **Drogue (Orange)** | Main `0.11 t / $480`, Drogue `0.08 t / $340` |
| `oops-prs-inline-125` | `PRS-I12 'Alize' Inline Parachute (1.25m)` | Slim `1.25 × 0.20 m` inline wafer (`0.66 m` FreeIva bore) | **Main (Blue)** / **Drogue (Orange)** | Main `0.34 t / $980`, Drogue `0.16 t / $520` |
| `oops-prs-radial-1` | `PRS-R1 'Levante' Compact Radial Parachute` | **Sleek, subtly curved ReStock-grade conformal pod** (`~0.24 × 0.44 × 0.080 m` slim, smooth organic crown + soft fillets, `-Y` outward) | **Main (Blue)** / **Drogue (Orange)** / **Drag (Yellow-Black)** | Main `0.16 t / $520`, Drogue `0.10 t / $340`, Drag `0.08 t / $320` |
| `oops-prs-radial-2` | `PRS-R2 'Monsoon' Heavy Radial Parachute` | **Sleek, subtly curved ReStock-grade conformal pod** (`~0.34 × 0.62 × 0.108 m` slim, smooth organic crown + soft fillets, `-Y` outward) | **Main (Blue)** / **Drogue (Orange)** / **Drag (Yellow-Black)** | Main `0.42 t / $1,150`, Drogue `0.22 t / $680`, Drag `0.24 t / $760` |

### Exact Role Performance Table (Must Match Existing Spec Targets!)
- **Inline 0.625m (`oops-prs-inline-0625`):**
  - `Main` (Blue, DGB): `clampMinP=0.01`, `defP=0.04`, `defAlt=1000`, `chuteMaxTemp=650`, `mhm=1.0`, `K_semi=82.5 (A=12)`, `K_full=550 (A=25)`, `riser=5.0+4.4`, `R=2.8`
  - `Drogue` (Orange, Ribbon): `clampMinP=0.005`, `defP=0.02`, `defAlt=2500`, `chuteMaxTemp=1600`, `mhm=0.25`, `K_semi=18 (A=6)`, `K_full=60 (A=12)`, `riser=5.2+3.8`, `R=1.6`
- **Inline 1.25m (`oops-prs-inline-125`):**
  - `Main` (Blue, DGB): `clampMinP=0.01`, `defP=0.04`, `defAlt=1000`, `chuteMaxTemp=650`, `mhm=1.0`, `K_semi=420 (A=30)`, `K_full=2800 (A=100)`, `riser=7.4+6.8`, `R=5.4`
  - `Drogue` (Orange, Ribbon): `clampMinP=0.005`, `defP=0.02`, `defAlt=2500`, `chuteMaxTemp=1600`, `mhm=0.25`, `K_semi=42 (A=12)`, `K_full=140 (A=20)`, `riser=6.8+4.8`, `R=2.1`
- **Compact Radial (`oops-prs-radial-1`):**
  - `Main` (Blue, DGB): `clampMinP=0.01`, `defP=0.04`, `defAlt=1000`, `chuteMaxTemp=650`, `mhm=1.0`, `K_semi=210 (A=20)`, `K_full=1400 (A=56)`, `riser=6.2+5.8`, `R=4.2`
  - `Drogue` (Orange, Ribbon): `clampMinP=0.005`, `defP=0.02`, `defAlt=2500`, `chuteMaxTemp=1600`, `mhm=0.25`, `K_semi=28.5 (A=10)`, `K_full=95 (A=18)`, `riser=5.6+4.4`, `R=1.95`
  - `Drag` (Yellow-Black, Cruciform, `groundOnly=true`, `autoCutSpeed=5.0`, `semiSpeed=1.5`, `deploySpeed=0.6`): `clampMinP=0.04`, `defP=0.04`, `defAlt=50`, `chuteMaxTemp=800`, `mhm=0.8`, `K_semi=8.4 (A=4.2)`, `K_full=28 (A=8)`, `riser=7.5+5.0`, `R=2.4`
- **Heavy Radial (`oops-prs-radial-2`):**
  - `Main` (Blue, DGB): `clampMinP=0.01`, `defP=0.04`, `defAlt=1000`, `chuteMaxTemp=650`, `mhm=1.0`, `K_semi=501 (A=35)`, `K_full=3340 (A=120)`, `riser=8.0+7.4`, `R=6.0`
  - `Drogue` (Orange, Ribbon): `clampMinP=0.005`, `defP=0.02`, `defAlt=2500`, `chuteMaxTemp=1600`, `mhm=0.25`, `K_semi=72 (A=16)`, `K_full=240 (A=32)`, `riser=8.0+5.5`, `R=2.8`
  - `Drag` (Yellow-Black, Cruciform, `groundOnly=true`, `autoCutSpeed=5.0`, `semiSpeed=1.5`, `deploySpeed=0.6`): `clampMinP=0.04`, `defP=0.04`, `defAlt=50`, `chuteMaxTemp=800`, `mhm=0.8`, `K_semi=28.5 (A=10)`, `K_full=95 (A=20)`, `riser=10.5+6.5`, `R=3.6`

### Orthogonal Role-Trim Material Pattern (Zero 3×3 Texture Explosion)
Give each housing TWO KSP `KSP/Bumped Specular` materials (plus `PRS_StatusLEDMat` on `StatusLED` + `PRS_CanopyMat` on canopies):
1. `PRS_HousingMat`: main ceramic/thermal/metal shell, gunmetal flanges, bay interior, packed bag (`housingFinish` B9 switcher swaps `white` / `dark` / `metal` `_DIFF.png` on `HousingRoot`).
2. `PRS_RoleTrimMat`: clean non-overlapping structural trim bands / end-cap accent collar / door stripe faces (NO floating 0.25 mm overlays — actual clean mesh polygons!) whose `parachuteRole` B9 switcher swaps `oops_prs_role_main_blue_DIFF.png` (ReStock Blue + `MAIN`), `oops_prs_role_drogue_orange_DIFF.png` (ReStock Orange + `DROGUE`), or `oops_prs_role_drag_yellow_DIFF.png` (Yellow/Black Hazard Chevrons + `DRAG`)!
- This yields **3 Roles × 3 Finishes × 4 Canopy Patterns = 36 crisp combinations** with tiny colocated textures!
- Inside `RiserRig`, include `Canopy_Main` + `RiserLines_Main` (and `Canopy_Drogue` + `RiserLines_Drogue`, plus `Canopy_Drag` + `RiserLines_Drag` on radials), all skinned to the single shared 11-bone `CanopyArmature` (`B_RiserBase` .. `B_Lobe_W`), toggled cleanly by `parachuteRole` `transform = Canopy_Main` / `transform = RiserLines_Main` (note: remember B9 `transform` enables listed transforms and disables transforms listed in other subtypes — keep ALL canopy/riser transforms tagged `Icon_Hidden`!).
- **Unified CanopyArmature Skirt Plane per Part:** Align all role canopies inside a given part to that part's unified `riser_len + skirt_len` so `B_CanopySkirt` sits at the exact skirt plane of every role variant (`0.0 m` offset):
  - `oops-prs-inline-0625`: `riser = 5.0 m` + `skirt = 4.4 m` (`9.4 m` to skirt) | Main `R=2.8 m`, Drogue `R=1.6 m`
  - `oops-prs-inline-125`: `riser = 7.2 m` + `skirt = 6.8 m` (`14.0 m` to skirt) | Main `R=5.4 m`, Drogue `R=2.1 m`
  - `oops-prs-radial-1`: `riser = 7.0 m` + `skirt = 5.5 m` (`12.5 m` to skirt) | Main `R=4.2 m`, Drogue `R=1.95 m`, Drag `R=2.4 m` (`4.8 m` cruciform span)
  - `oops-prs-radial-2`: `riser = 9.5 m` + `skirt = 6.5 m` (`16.0 m` to skirt) | Main `R=6.0 m`, Drogue `R=2.8 m`, Drag `R=3.6 m` (`7.2 m` cruciform span — streams well behind `Helios 2` vertical stabilizers with zero clipping!)
