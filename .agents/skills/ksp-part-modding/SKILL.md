---
name: ksp-part-modding
description: >-
  4-phase Gemini-only pipeline for designing, modeling, shading, baking, and
  installing ReStock-calibrated bespoke KSP .mu part mods (Nano Banana concepts
  + 1-agent-per-face headless Blender 4.2.9 LTS clay builders + Cycles ReStock
  look-dev + silent automated .mu QA & install). Load whenever creating custom
  KSP parts or parametric multi-size hardware families.
---

# OOPS Custom KSP Part Mod Pipeline (4-Phase Gemini-Only)

Gated 4-phase workflow for native KSP `.mu` part packs (`GameData/OOPS_Parts/`) without touching Unity Editor. All geometry, shading, baking, and export run via **Gemini `self` agents + headless Blender `4.2.9 LTS` (`/home/schau/.local/bin/blender`)** and independent **Gemini `Photo Analyst`** (`research`) QA.

---

## Conversation Rules (Every Phase)

- **Describe things like a normal person, not a blueprint (`AGENTS.md` orange-tail rule):** Talk in simple, obvious visual strokes — overall shape, main colors, and how it attaches. Save exact dimensions, mechanical internals, and shader specifics for `spec.md`, `ground_truth.md`, and code.
- **Keep simple parts simple:** Do not inflate a straightforward part with extra sub-pieces, invented surface details, or artificial "faces" just to fit a template.
- **Stick to the few things that actually need a decision:** Only discuss the high-level choices that matter to the operator (for example: general shape, mount style, paint variants), and settle them one at a time if there are 3 or more.
- **Show images instead of writing descriptions:** At review gates, point to the renders with a short plain note rather than narrating every detail on screen.

---

## Non-Negotiable Gate Rules

1. **Entry Discussion Before Every Phase:** Never start work in Phase `N` until the phase's entry discussion points are aligned with the operator.
2. **Hard Per-Phase Operator Sign-Off (`Phase N -> STOP -> Explicit GO -> Phase N+1`):** Never create `scratch/<project>/phase{N+1}/`, write Phase `N+1` scripts, or launch Phase `N+1` agents without explicit operator sign-off on Phase `N`. Any critique or tweak means Phase `N` stays open — fix, re-verify with `Photo Analyst`, and re-present inside Phase `N` (never defer fixes to a later phase).
3. **Zero Coloring in Phase 1 / Frozen Geometry in Phase 2:** Phase 1 renders use strictly neutral untextured clay (zero textures, zero color). Phase 2 freezes Phase 1 geometry and authors all materials, textures, and finish variants.
4. **1 Dedicated Agent Per Agreed Component/Face in Phase 1:** Every distinct physical piece or face agreed in Phase 0 gets its own dedicated Gemini `self` agent writing only its own file (`src/part_<name>.py` or `src/face_<name>.py`) against `FACE_CONTRACT.md` — never invent artificial subdivisions for simple parts.
5. **Fix `Photo Analyst` Defects Before Asking for Sign-Off (Phases 1–3):** Never present Phase 1, 2, or 3 Blender/export renders to the operator while `Photo Analyst` reports clipping, Z-fighting, bad seams, or broken geometry. Do **not** waste turns running `Photo Analyst` on Phase 0 Nano Banana concepts that the operator is reviewing directly.

---

## The 4-Phase Pipeline

### Phase 0 — Concept Design (Nano Banana Only — Zero Blender, Zero 3D Code)
- **Entry Discussion:** What the part is and what it mounts on; the distinct physical pieces/views to concept (only real components — e.g., connector, main body, texture variants); visual style and ReStock look.
- **Work:**
  1. Pull live ReStock visual references into `scratch/<project>/phase0/ref/`.
  2. **Dependency-ordered concepts, 1 focused subject per image, strictly 1 call at a time:** Generate and align independent base pieces first (mounting connectors and standalone part shapes) before anything that depends on them. Only once the base shapes are approved, generate dependent sheets in order: texture/color variants using the locked shapes, and finally the combined Hero view using all locked pieces. To eliminate cross-contamination, keep every image to one focused subject: split distinct shapes/parts/sides into separate images, and **when concepting texture or color variants, show them on ONE part only (never all parts in a family together)**. Run `image-generator` strictly **1 call at a time (never in parallel)** to minimize `503` capacity errors. Always spawn a **brand-new `image-generator` subagent** whenever regenerating a bad concept (never reuse an old poisoned thread). Transient `503` capacity errors will still happen — **just keep retrying automatically (do not stop to ask the operator)** until the image succeeds, then immediately convert/`mv` (never `cp`) out of `.gemini/brain/` into `scratch/<project>/phase0/<name>.webp` and hand it straight to the operator (skip `Photo Analyst` in Phase 0).
  3. **Crop out anything unwanted before locking:** If a concept contains a good panel next to an unwanted view or inset, physically crop out the unwanted area with `/usr/bin/ffmpeg` before locking the image so Phase 1/2 agents are never tempted to copy it.
  4. **Combined Hero concept last (`scratch/<project>/phase0/hero.webp`):** Generated only after all base shapes, connectors, and texture variants are approved, referencing those locked images directly.
  5. Write compact `scratch/<project>/phase0/spec.md` locking the agreed components, roles, proportions, and an explicit **Take / Ignore** note for every locked Phase 0 image so Phase 1 and Phase 2 agents know exactly what to build and what minor AI quirks to ignore.
- **Exit Gate:** Operator explicitly approves every concept and the combined hero view.

### Phase 1 — Kinematics & Pure Untextured 3D Geometry (Neutral Clay Only)
- **Entry Discussion:** Exact meter dimensions and hull clearances; attach/symmetry and motion (axes, travel range, stowed vs deployed); which concept details are real 3D geometry vs left for Phase 2 textures.
- **Work:**
  1. Build pure-Python `src/kinematics.py` + `src/test_kinematics.py` (`0` collisions, `0` coplanar overlaps, `>= 2 mm` clearances, verified Blender -> `io_object_mu` -> Unity attach/mirror/hinge axis proofs) and `src/FACE_CONTRACT.md` (exact shared seams, bounds, neutral clay shader). Run `test_kinematics.py` in `.venv/bin/python` until PASS.
  2. Spawn **1 dedicated Gemini `self` agent per agreed component/face** (`src/part_<name>.py` or `src/face_<name>.py`) building final-grade untextured clay geometry against `FACE_CONTRACT.md` and `phase0/<name>.webp`.
  3. Assemble all faces onto the live KSP parent `.mu` in headless Blender `4.2.9 LTS` (`src/assemble_phase1.py`), render pure untextured clay orthographics + seam close-ups (`scratch/<project>/phase1/*.webp`) + animated ping-pong `.gif` (if animated).
  4. Run independent `Photo Analyst` QA on combined seams, clearances, and motion; fix only affected face files if defects appear.
- **Exit Gate:** `test_kinematics.py` PASS + `Photo Analyst` PASS + operator explicitly approves 3D shape, mounting fit, and animation.

### Phase 2 — Textures & ReStock Look-Dev (Geometry Frozen)
- **Entry Discussion:** Which `B9PartSwitch` finish variants to build; material finish per face (matte ceramic, dark thermal, brushed metal, gunmetal, etc.); paneling/seam style, decals, emissives, and wear level.
- **Work:**
  1. Keep Phase 1 geometry frozen; author Cycles PBR materials and surface detail calibrated to live imported ReStock `.mu` parts & `phase0/ref/`.
  2. Render side-by-side Cycles ReStock parity sheets and all finish variants (`scratch/<project>/phase2/*.webp`).
  3. Run independent `Photo Analyst` QA (zero clipping, zero flat fills, zero Z-fighting, ReStock parity match); fix any defects before presenting.
- **Exit Gate:** `Photo Analyst` PASS + operator explicitly approves the final look.

### Phase 3 — Bake, Automated QA & Install (Single Combined Shipping Phase)
- **Entry Discussion:** In-game stats (mass, cost, temp/crash limits, aerodynamic/functional tuning, multi-size scaling) and career placement (tech tree node, editor category, `VABOrganizer` subcategory).
- **Work (runs end-to-end without stopping for raw bake files):**
  1. Preserve continuous smooth vertices, unwrap non-overlapping 2D UVs, bake Cycles AO + detail `2048×2048` `_DIFF.png` (Smoothness in Alpha) + OpenGL `+Y` `_NRM.png` (`t_bump.type = True`), and export `.mu` + `.cfg` (`B9PartSwitch`, rigid colliders) to `scratch/<project>/build/export/`.
  2. Run all 4 automated pre-install QA gates silently (auto-fix and re-export if any fail):
     - `test_kinematics.py` PASS
     - `.venv/bin/python tools/mu_parser.py --mu <path.mu>` (`0` errors)
     - Independent `Photo Analyst` PASS on **re-imported `.mu` round-trip render** side-by-side with live ReStock `.mu` parts
     - Craft Studio (`.venv/bin/python tools/studio_server.py`) visual/mesh check clean
  3. Copy **ONLY** clean KSP mod files (`.mu`, `.cfg`, `_DIFF.png`, `_NRM.png`, patches, built DLL if any) into `mods/OOPS_Parts/GameData/OOPS_Parts/` and live `GameData/OOPS_Parts/`.
  4. Wire `CTT`, `VABOrganizer` (`0` `Misc`, explicit `@PART[...]:FINAL` blocks — never `@VABORGANIZER[#key[val]]`), `OOPS_PartBadges.dll`, and `MODS.md`; run `.venv/bin/python tools/parts.py --rebuild` and `.venv/bin/python tools/lint.py` (`0/0`); delete `scratch/<project>/`.
- **Exit Gate:** Installed, cataloged, lint-clean — ready for operator in-game verification and git commit.

---

## Verified ReStock, Blender 4.2.9 LTS & KSP Ground Truth

### 1. Live ReStock Material Calibration (`KSP/Bumped Specular`)
- Shader defaults: `_Color = (1, 1, 1, 1)`, `_SpecColor = (0.7529, 0.7529, 0.7529, 1.0)`, `_Shininess ≈ 0.30` (never plastic `0.55+`).
- **Ceramic Off-White:** `RGB [189–197, 190–198, 189–197]`, Smoothness Alpha `46–56/255` (never chalky `225+`).
- **Gunmetal / Flanges / Bay Walls:** `RGB [78–118, 82–122, 86–128]`, Alpha `125–165/255` (chamfer edge highlights `~185`).
- **Dark Thermal:** Matte charcoal `RGB [46–56, 50–60, 56–66]`, Alpha `28–42/255`.
- **Bare Metal (`7075-T6`):** `RGB [164–182, 170–188, 176–194]`, Alpha `120–150/255`.
- **Other Alphas:** Chrome/gold Kapton `185–235`; anodized Ti `55–85` (chamfers `140–160`); matte EPDM/crevices `15–35`.
- **Normal Maps (`_NRM.png`):** 8-bit RGB OpenGL `+Y` tangent-space (`neutral = (128, 128, 255)`, relief `R/G ~25–230`) with `t_bump.type = True`.
- **Aerospace Weathering:** Silver chamfer burnishing, `MoS2` dark dry-film lube on hinge pins, subtle straw-gold/blue temper tint near plumes, dry dust in crevices — never junkyard orange rust.

### 2. Geometry, Coordinates & Blender `4.2.9 LTS` Constraints
- **Anti-Shimmer:** `>= 2.0 mm` clearance between sub-parts, zero coplanar faces, zero floating thin overlay strips, continuous shared vertices (never disconnected swatch cubes).
- **Blender -> `io_object_mu` -> Unity Axis Law:** Blender `(X, Y, Z)` -> Unity `(X, Z, Y)` (`+Z` Blender = `+Y` Unity nose). Radial parts with `node_attach = 0,0,0, 0,0,-1` use Blender `-Y` -> Unity `-Z` outward and `+Y` -> `+Z` inward (`+12..22 mm` conformal tuck). Always prove attach, mirror, and hinge axes mathematically in `test_kinematics.py`.
- **Blender Binary & Headless Render:** `/home/schau/.local/bin/blender` (`4.2.9 LTS`, never `apt`'s `3.0.1`). Always **Cycles CPU + `OPENIMAGEDENOISE` + `AgX`** (`exposure ≈ -0.50`, never headless EEVEE Next).
- **Blender 4.2 API Rules:** No `mesh.use_auto_smooth` (use smooth shading + `EDGE_SPLIT` `~32–36°` on CNC metal; zero `EDGE_SPLIT` + `SUBSURF` level 2 on molded rubber). Use Principled BSDF v2 sockets (`"Specular IOR Level"`, `"Coat Weight"`, `"Anisotropic"`) and `ShaderNodeMix` (`data_type = 'RGBA'`). Run `recalc_face_normals` + `bm.normal_update()` before `bmesh.ops.bevel` and guard `if f.is_valid:`. Tighten `ShaderNodeBevel` (`bevel_radius ≈ 0.0032`, `bevel_mask from_min ≈ 0.065`, `pointy_mask from_min ≈ 0.545`).
- **Contact Sheets & GIFs:** `.venv` has no Pillow — use `/usr/bin/ffmpeg` (`Go-Bold.ttf` / `Go-Mono.ttf`, 2-pass `palettegen`/`paletteuse` for GIFs, **always `:expansion=none`** on every `drawtext`).

### 3. KSP Packaging, Texture Colocation & kRPC `0.8.0`
- **Colocation Rule:** KSP `Load(Model)` resolves bare `.mu` texture names only inside the **same directory as `<part_id>.mu`** (`GameData/OOPS_Parts/Parts/<family>/`). Colocate all `_DIFF.png` variants and `_NRM.png` beside `.mu`, use plain `MODEL { model = OOPS_Parts/Parts/<family>/<part_id> }`, and point `ModuleB9PartSwitch` `TEXTURE` (`currentTexture`, `baseTransform`, `shaderProperty = _MainTex`) at the variant stems (`affectDragCubes = false` if custom drag cubes are managed).
- **Colliders:** Prefer rigid primitive colliders parented to animated transforms with `ModuleAnimateGeneric` (`allowDeployLimit = true`, `12–16 m/s` crash tolerance) over bouncy `ModuleWheelSuspension`.
- **kRPC `0.8.0` Control:** Native reflection via `part.modules` — works out of the box with stock `ModuleAnimateGeneric` (`Deploy Limit` / `Deploy`) or custom `net472` `PartModule` (`OOPS_Parts.dll` via `mods/OOPS_Parts/plugin/build.sh` using `[KSPField]` / `[KSPEvent]` / `[KSPAction]`).
