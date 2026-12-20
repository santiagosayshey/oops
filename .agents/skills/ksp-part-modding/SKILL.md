---
name: ksp-part-modding
description: >-
  Phased pipeline for designing, modeling, shading, baking, and exporting bespoke
  KSP .mu part mods in Blender 4.2 LTS + io_object_mu for the OOPS career save.
  Load whenever creating custom KSP parts, parametric multi-size hardware families,
  or Blender-to-KSP visual look-dev and texture bakes.
---

# OOPS Custom KSP Part Mod Pipeline

Standard 5-phase gated workflow for building native KSP `.mu` part packs (`GameData/OOPS_Parts/`) without touching Unity Editor. Never skip straight to `.mu` export — lock silhouette, 3D kinematics, and PBR look-dev before baking textures or writing part configs.

---

## 5-Phase Gated Workflow

| Phase | Owner / Tools | Deliverables | Exit Gate |
|---|---|---|---|
| **0. Concept & Spec** | `image-generator` (Nano Banana) + Main Orchestrator | Curated concept sheets in `mods/<Pack>/renders/` + `mods/<Pack>/spec.md` with **inline relative images** (`![...](renders/...)`) for VS Code preview | Operator approves silhouette, proportions, attachment seams, variants, naming heritage, and size progression |
| **1. Parametric 3D Blockout & Kinematics** | `self` subagent -> `mods/OOPS_Parts/blender/` + headless Blender `4.2.9 LTS` + `ffmpeg` | Pure-Python `kinematics.py` + `test_kinematics.py` (`0` collisions / `0` rod pull-out across all frames) + `builder.py` + `.blend` + 4-state blockout grid + macro sub-part sheet + **animated ping-pong GIF** | Operator signs off on real 3D shapes, clearances, and full deploy/stow motion |
| **2. PBR Look-Dev & Geometry Polish** | `self` subagent -> `materials_pbr.py` + Cycles PBR renders | Refined organic/machined meshes (`SubSurf` rubber, chamfered CNC metal) + procedural Cycles PBR shaders + finish variants (`Flight Metal` default + `Dark Thermal`) + high-res macro renders | Visually inspected (`read_file`) — zero clipping, zero Z-fighting, operator approves final materials & variants |
| **3. UV Bake & Single-Part `.mu` Prototype** | `self` subagent -> Blender UV unwrap + Cycles bake + Taniwha `io_object_mu` | `2048×2048` `_DIFF` (Smoothness in Alpha for `Deferred`) + `_NRM` maps, single hero `.mu` + `.cfg` (`B9PartSwitch`, `ModuleAnimateGeneric`, rigid colliders) | `tools/mu_parser.py` parses `0` errors -> verified in Craft Studio (`/studio`) + live KSP VAB/pad/flight test |
| **4. Parametric Family Rollout & Ecosystem Wiring** | `self` subagent -> parametric generator across all sizes | Full diameter family (`0.625 m`–`7.5 m`) in `GameData/OOPS_Parts/`, `CTT` tech nodes, `VABOrganizer` subcategories (`0` `Misc`), auto-badged via `OOPS_PartBadges.dll`, documented in `MODS.md` Section 1 | `tools/parts.py` catalogs all parts, `tools/lint.py` `0/0`, clean in-game VAB & flight check |

---

## Architecture & Design Principles

1. **Split pure math from `bpy`:** Keep all kinematics, dimensions, and clearance assertions in a pure-Python module (`kinematics.py`) with a standalone `test_kinematics.py` runnable inside `.venv/bin/python` (sandboxed) before ever invoking Blender.
2. **Stack-node wrap-collar trick (zero bulky spacer drums):** Place `node_stack_top` and `node_stack_bottom` tightly at `Y ≈ 0` (`Z ≈ 0` in Blender) so the part adds negligible stack height, while forged mounting lugs extend `+Y` at the exact outer diameter (`R = D/2`) to hug whatever tank sits above.
3. **Rigid animated colliders over `ModuleWheelSuspension`:** KSP's wheel suspension bounces and jitters on slopes and physics load. Use static primitive box/capsule/cylinder colliders parented to animated transforms with `ModuleAnimateGeneric` (`allowDeployLimit = true`) and `12–16 m/s` crash tolerance.
4. **Combine orthogonal variants inside one part via `B9PartSwitch`:** Pair independent `ModuleB9PartSwitch` modules (`LegCount`: `3`/`4`/`6` matching KSP's native VAB symmetry with automatic `addedMass`/`addedCost`; `FrameStyle`: `Slim Flange` / `Compact Rimless`; `FootpadStyle`; `Finish`: `Flight Metal` / `Dark Thermal` texture swap) to keep VAB part count lean.
5. **Authentic aerospace weathering (never junkyard orange rust):** Real spacecraft hardware uses `7075-T6` aluminum, `Ti-6Al-4V` titanium, and `316` stainless. Show wear via bright silver chamfer edge-burnishing on anodized titanium, `MoS2` dark metallic dry-film lube on hinge pins, subtle straw-gold/blue plume temper tint on lower nozzle-facing clevises, and dry fine regolith dust in AO crevices/rubber folds.

---

## Verified Toolchain & Technical Gotchas (WSL2 Ubuntu 22.04 + Blender 4.2 LTS)

- **Blender binary:** `/home/schau/.local/bin/blender` -> `~/.local/opt/blender-4.2.9-linux-x64/blender` (`4.2.9 LTS` tarball; never use Ubuntu 22.04 `apt`'s outdated `3.0.1`). Because `~/.local/opt/` is outside the workspace, run Blender commands with `BypassSandbox: true` as a single clean command (never chained) after all Python generation and unit tests pass inside the sandbox.
- **Headless rendering in WSL2:** Always use **Cycles CPU + `OPENIMAGEDENOISE` + `AgX`** (`scene.render.engine = 'CYCLES'`, `cycles.device = 'CPU'`, `cycles.use_denoising = True`). Avoid EEVEE Next in `--background` headless WSL2 (no EGL display). Keep studio `view_settings.exposure` around `-0.50` so machined aluminum dishes never clip white.
- **Blender 4.2 API constraints:**
  - Never use deprecated `mesh.use_auto_smooth`. Use smooth polygon shading + `EDGE_SPLIT` (`~32–36°`) on hard CNC metal, and **zero `EDGE_SPLIT`** + `SUBSURF` (level 2) on soft molded rubber (dust boots, seals).
  - Use Principled BSDF v2 socket names (`"Specular IOR Level"`, `"Coat Weight"`, `"Anisotropic"`), and `ShaderNodeMix` (`data_type = 'RGBA'`).
  - `bmesh.ops.bevel` invalidates face references: always run `bmesh.ops.recalc_face_normals` + `bm.normal_update()` before beveling and guard `if f.is_valid:` on every face material assignment.
  - Tighten `ShaderNodeBevel` edge-wear masks (`bevel_radius ≈ 0.0032`, `bevel_mask from_min ≈ 0.065`, `pointy_mask from_min ≈ 0.545`) so silver edge wear stays strictly on sharp chamfers and never bleeds across smooth cylindrical barrels.
- **Contact sheets & GIFs without Pillow:** `.venv` does not bundle Pillow; use system `/usr/bin/ffmpeg` (`Go-Bold.ttf` / `Go-Mono.ttf`, 2-pass `palettegen`/`paletteuse` for GIFs) and **always set `:expansion=none`** on every `drawtext` filter so `%` characters (like `0%`) are never swallowed as format tokens.
- **Visual inspection gate:** Always inspect every rendered sheet with `read_file` before presenting to the operator (catches hot exposure, rim corner Z-fighting, and label overlap immediately).
- **KSP `Deferred` + `KSP/Bumped Specular` bake targets (Diffuse Alpha = Smoothness `0..255`):**
  - Mirror-chrome pistons & crinkled gold Kapton: `185–235`
  - Brushed `7075` aluminum & stainless bellows: `100–145`
  - Anodized dark titanium: `55–85` (burnished edges `140–160`)
  - Matte molded EPDM rubber & dusty crevices: `15–35`
- **VAB Organizer & ModuleManager hygiene:** Target `VABOrganizer` subcategories via explicit `@PART[...]:FINAL` blocks (never `@VABORGANIZER[#key[val]]`, which silently matches `0` parts in MM). Keep `OOPS_PartBadges.dll` source in `mods/OOPS_Patches/part_badges/` so new `GameData/OOPS_Parts/` assets automatically get `[Mod: OOPS Aerospace]` RMB footers.

---

## KSP Mod Packaging, Custom Categories & kRPC Control API

### 1. Canonical `GameData/OOPS_Parts/` Layout
```text
GameData/OOPS_Parts/
├── Parts/<family>/<part_id>.mu                # Exported via io_object_mu
├── Parts/<family>/<part_id>.cfg               # MODEL { model = ... }, rigid colliders, B9PartSwitch, PartModule
├── Parts/<family>/<family>_<finish>_DIFF.png  # Colocated RGB albedo + Smoothness in Alpha (Deferred-tuned)
├── Parts/<family>/<family>_NRM.png            # Colocated baked tangent-space normal map
├── Plugins/OOPS_Parts.dll                     # Optional net472 PartModule (source in mods/OOPS_Parts/plugin/)
└── Patches/OOPS_Parts_VABOrganizer.cfg        # VABOrganizer subcategory + optional CCK suite tag (0% dup)
```
- **Texture colocation rule (`Load(Model)` ground truth):** KSP's `Load(Model)` resolves bare texture names stored inside `.mu` materials strictly within the **same directory as the `.mu` file** (`Parts/<family>/`), never in a sibling `Textures/` folder (placing textures in `Textures/` causes `_MainTex == null` / `_BumpMap == null` in the VAB). Always output default `_DIFF.png`, alternate finish `_DIFF.png`, and `_NRM.png` directly alongside `<part_id>.mu` inside `Parts/<family>/`, use a plain `MODEL { model = OOPS_Parts/Parts/<family>/<part_id> }` block (no `texture =` remap), and configure `ModuleB9PartSwitch` `TEXTURE` nodes with `currentTexture = <default_diff_stem>` + `baseTransform = <ModelNode>` + `shaderProperty = _MainTex` pointing at `OOPS_Parts/Parts/<family>/<variant_diff_stem>`.
- **Custom category wiring:** Set `category = Ground` (or `none` + single `cck-oops-*` tag for exclusive CCK suites like `Rovers` / `Planetary Bases` / `Space Stations` / `Life Support`) and assign `VABORGANIZER { organizerSubcategory = ... }` directly inside the part `.cfg` (or `Patches/OOPS_Parts_VABOrganizer.cfg`) so new parts land cleanly with `0` `Misc` and `0%` duplication.
- **Mod RMB footer:** Add `"OOPS_Parts" -> "OOPS Aerospace"` in `mods/OOPS_Patches/part_badges/ModRegistry.cs` (or rely on the automatic PascalCase fallback) so every part gets its `[Mod: OOPS Aerospace]` RMB footer automatically.
- **Career catalog & Craft Studio:** Run `.venv/bin/python tools/mu_parser.py` on every exported `.mu` (`0` errors) and `.venv/bin/python tools/parts.py --rebuild "<query>"` after restarting KSP so Craft Studio (`/studio`) and `tools/inspect_craft.py` recognize the new parts immediately.

### 2. Exposing Custom Parameters to kRPC (`0.8.0`) — Zero Custom RPC Server Needed
kRPC `0.8.0` reflects every KSP PAW field, button, and action group on any `PartModule` (stock or custom C#) natively via `part.modules`:
- **Tier 1 — Stock `ModuleAnimateGeneric` (`allowDeployLimit = true`):**
  - Already controllable from Python with zero C# code via `mod.set_field_float("Deploy Limit", value)` (e.g. `40.0` = Steep `30°`, `70.0` = Nominal `45°`, `100.0` = Wide `60°`) + `mod.trigger_event("Deploy")` / `vessel.control.gear = True`.
- **Tier 2 — Custom `net472` `PartModule` (`OOPS_Parts.dll`, compiled offline via `mods/OOPS_Patches/part_badges/build.sh` pattern):**
  - For richer domain parameters (e.g. `TargetSplayDeg`, `LegExtension`, `AutoLevelSlope`, or live readbacks like `CurrentSplayDeg` / `TouchdownContact`), decorate fields/methods with `[KSPField(guiActive = true, guiActiveEditor = true, isPersistant = true)]` + `[UI_FloatRange(...)]`, `[KSPEvent(guiActive = true)]`, and `[KSPAction]`.
  - kRPC automatically discovers and drives every `[KSPField]` / `[KSPEvent]` / `[KSPAction]` via `mod.get_field(...)`, `mod.set_field_float(...)`, `mod.trigger_event(...)`, and `mod.set_action(...)` — no custom kRPC protobuf service DLL required.
  - Keep mission-side wrappers as thin discrete triggers (e.g. setting target stance before landing, respecting `AGENTS.md` Rule 2 — zero bespoke flight/throttle loops).
