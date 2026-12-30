---
name: ksp-part-modding
description: >-
  Phased multi-model pipeline for designing, modeling, shading, baking, and
  exporting ReStock-calibrated bespoke KSP .mu part mods (Gemini Orchestrator +
  Nano Banana concepts + Gemini self / headless Blender 4.2.9 LTS builders +
  independent Gemini Photo Analyst & Craft Studio QA). Load whenever creating
  custom KSP parts, parametric multi-size hardware families, or Blender-to-KSP
  visual look-dev and texture bakes.
---

# OOPS Custom KSP Part Mod Pipeline (ReStock-First Multi-Model)

Standard gated workflow for building native KSP `.mu` part packs (`GameData/OOPS_Parts/`) without touching Unity Editor. Never skip straight to `.mu` export or deploy unverified assets into live `GameData/` — lock ReStock references, silhouette, 3D kinematics, PBR parity, and `.mu` round-trip verification first.

---

## Multi-Model Ownership & Separation of Duties

| Role | Agent / Tool | Responsibility |
|---|---|---|
| **Orchestrator & Release Gate** | **Gemini Main** | Scope, Phase 0 spec & `B9PartSwitch` consolidation plan, ReStock reference extraction, running headless Blender `4.2.9 LTS` / delegating builder subagents, enforcing hard per-phase operator sign-off gates, live `GameData/OOPS_Parts/` install (ONLY after QA passes), Craft Studio `/studio` sign-off, and git commits |
| **Concept Artist** | `image-generator` (**Nano Banana**) | Phase 0 orthographic + 3/4 hero concept sheets — **immediately `mv` (never `cp`) out of `.gemini/brain/` into `scratch/<project>/phase0/*.webp`** |
| **3D Geometry, Look-Dev & Export Builder** | **Gemini `self` subagent** *(default; or `tools/claude_worker.py` only when an active Claude subscription is available)* | Phases 1–4 pure-Python `kinematics.py` + `test_kinematics.py` and Blender `4.2.9 LTS` builders in `scratch/<project>/src/`, ReStock-calibrated Cycles PBR approval renders written directly to `scratch/<project>/phase{1,2,3,4}/*.webp` (plus ping-pong `.gif`), `.blend`/bakes/staged `export/` in `scratch/<project>/build/`, and offline C# plugin compiles (`build.sh` without `--deploy`). *(When using Gemini `self` subagents, write/test pure-Python scripts sandboxed in the subagent and invoke `/home/schau/.local/bin/blender` directly from Main to avoid 60s subagent sandbox prompts.)* |
| **Independent Visual Auditor** | `research` (**Photo Analyst**, per `photo-analyst` skill) | Unbiased visual review of Phase 0 concepts/skeleton, Phase 1 blockout/GIFs, Phase 2 side-by-side ReStock parity sheets, and Phase 3 **exported `.mu` round-trip renders** (never rely solely on the builder's self-review) |
| **Deterministic Gatekeepers** | `test_kinematics.py`, `tools/mu_parser.py`, `tools/studio_server.py`, `tools/parts.py`, `tools/lint.py` | Math/clearance/axis proofs (`0` collisions, `0` coplanar overlaps), binary `.mu` structure & shader checks (`0` errors), Craft Studio 3D mesh checks, catalog rebuild, and `0/0` lint |

---

## Hard Per-Phase Operator Sign-Off Gate (STOP Between Every Phase — Zero Exceptions)

1. **Explicit Approval Required Before Advancing (`Phase N -> STOP -> Explicit GO -> Phase N+1`):** Never create `scratch/<project>/phase{N+1}/`, write Phase `N+1` scripts, or launch a Phase `N+1` builder until the operator replies with an explicit, unambiguous sign-off on Phase `N` (e.g., *"Phase 0 approved, move to Phase 1"*). Silence, partial praise mixed with changes, or answering an unrelated question is **NOT** approval to advance.
2. **Critique or Design Tweaks = Stay in Current Phase (NEVER Advance on Feedback):** Any operator critique, size/shape tweak, connector change, or skin complaint on Phase `N` means **Phase `N` FAILED its exit gate**. Stay strictly inside Phase `N` (`scratch/<project>/phaseN/`), iterate Phase `N`'s deliverables until every critique item is resolved, re-verify with `Photo Analyst`, re-present Phase `N`, and wait for explicit Phase `N` approval — **never** defer Phase `N` fixes into Phase `N+1` (*"we'll fix that in Phase 2"* is strictly forbidden).
3. **No Vibes into Phase 1 (`skeleton_views.webp` Mandatory in Phase 0):** Phase 0 is never complete from Nano Banana concepts alone. Before Phase 0 can close, it must deliver and pass operator sign-off on **both** the meter-accurate orthographic 3D volume & connector skeleton (`src/skeleton.py` + `test_skeleton.py` + `phase0/skeleton_views.webp` mounted on the live KSP parent `.mu`) **and** the skeleton-anchored concept sheets + `spec.md`, so Phase 1 builds against concrete coordinates rather than vibes.
4. **Fix `Photo Analyst` Defects Before Asking for Phase Sign-Off:** If `Photo Analyst` flags Z-fighting, clipping, wrong faces, or broken geometry in Phase `N`, fix and re-render inside Phase `N` *before* asking the operator to sign off Phase `N`.

---

## Gated Pipeline (Non-Negotiable Sequence)

| Phase | Owner / Tools | Deliverables | Exit Gate |
|---|---|---|---|
| **0. Alignment, ReStock Reference Pack, Skeleton & Face Concepts** | Main Orchestrator + `research` + `image-generator` (Nano Banana) | (a) Grounded career/fleet/cargo/part-fit alignment & `B9PartSwitch` consolidation plan; (b) **Early ReStock Reference Pack** in `scratch/<project>/phase0/ref/` (live sibling `.dds` decoded v-flipped PNGs + `.mu` bounds + multi-view studio renders + feature macros like command-pod RCS ports + `ground_truth.md`); (c) **Face/Zone Decomposition & 3D Volume Skeleton** (`src/skeleton.py` + `test_skeleton.py` + `phase0/skeleton_views.webp` locking real physical clearances before drawing); (d) **Skeleton-Anchored Hero + Per-Face Concept Sheets** moved straight into `scratch/<project>/phase0/*.webp` (label-free, anchored to both `skeleton_views.webp` and live ReStock renders) + `spec.md` | Operator approves grounded specs/roster, verified 3D skeleton proportions, and hero + per-face concepts before launching Phase 1 |
| **1. Parametric 3D Blockout & Kinematics (Parallel Face Split for Hero Parts)** | Shared foundation (`kinematics.py`, `test_kinematics.py`, `mesh_utils.py`, `face_core.py`, `FACE_CONTRACT.md`) -> parallel `tools/claude_worker.py run` (`claude-opus-5-6`) + headless Blender `4.2.9 LTS` + `ffmpeg` | Pure-Python `kinematics.py` + `test_kinematics.py` (`0` collisions, `0` coplanar overlaps, `>= 2 mm` clearances, verified Blender->Unity attach/deploy/RCS/trigger axis signs); for multi-face hero parts, run **1 dedicated `claude-opus-5-6` worker per face** (`--job <slug>-<face>`) against `FACE_CONTRACT.md` (zero overlapping files, `threads=2` solo self-check previews in `phase1/preview_<face>.webp`) so each face gets full craft and surgical `--resume` fixes without touching approved faces; `builder.py` assembles all faces -> 4-state hero grid, 6-face seam macro sheet (`*.webp`), and **animated ping-pong GIF** in `scratch/<project>/phase1/` | `test_kinematics.py` PASS + Independent Gemini `Photo Analyst` PASS on combined seams & motion frames + operator signs off on all faces & animations |
| **2. ReStock-Calibrated PBR Look-Dev & Parity** | `tools/claude_worker.py run` (`claude-opus-5-6`) | Cycles PBR materials calibrated to `phase0/ref/*.png` & `ground_truth.md` (subtle ceramic variation, crevice AO, brushed-metal grain, tight bevel wear, lit/unlit emissives, restrained decals) + **side-by-side Cycles parity sheet next to live imported ReStock `.mu` parts** in `scratch/<project>/phase2/*.webp`. *(When parallel Phase 1 face builders already deliver frozen, final-grade geometry, run a **Lean Phase 2**: freeze geometry and focus purely on PBR shaders, weathering, and ReStock parity.)* | Independent Gemini `Photo Analyst` PASS on ReStock parity sheet (zero clipping, zero flat fills, zero Z-fighting) + operator approval |
| **3. UV Bake, `.mu` Export & Pre-KSP Round-Trip QA** | `tools/claude_worker.py run --resume` (`claude-opus-5-6`) -> `scratch/<project>/build/export/` | Continuous-vertex meshes, non-overlapping 2D UVs, real Cycles AO + detail `2048×2048` `_DIFF.png` (Smoothness Alpha) + OpenGL `+Y` `_NRM.png` (`t_bump.type = True`), staged `.mu` + `.cfg` (`B9PartSwitch`, rigid colliders) + **exported `.mu` round-trip render side-by-side with live ReStock `.mu` parts** in `scratch/<project>/phase3/*.webp` | **ALL 4 REQUIRED BEFORE TOUCHING KSP:** (1) `test_kinematics.py` PASS, (2) `tools/mu_parser.py --mu` `0` errors, (3) Independent `Photo Analyst` PASS on `.mu` round-trip parity sheet, (4) Craft Studio `/studio` visual/mesh check |
| **4. Family Rollout, KSP Install & Cleanup** | `claude_worker.py` stages family in `scratch/<project>/build/export/` -> Main Orchestrator ships to `mods/` & live `GameData/` | Copy **ONLY** the approved KSP mod files (`.mu`, `.cfg`, `_DIFF.png`, `_NRM.png`, patches, built DLL) into `mods/OOPS_Parts/GameData/OOPS_Parts/` and live `GameData/OOPS_Parts/` (QA screenshots in `scratch/<project>/phase4/*.webp`); wire `CTT`, `VABOrganizer` (`0` `Misc`), `OOPS_PartBadges.dll`, `MODS.md`; then **delete `scratch/<project>/`** — zero renders, scratch, or phase scripts in `mods/` | `tools/parts.py --rebuild` catalogs all parts, `/studio` + live KSP VAB/flight check clean, `scratch/<project>/` removed, `tools/lint.py` `0/0` |

---

## Headless `claude-opus-5-6` Worker Protocol (`tools/claude_worker.py`)

Always invoke Claude via `tools/claude_worker.py` (never raw silent subagents) so turns, tool actions, and USD spend stream transparently to `logs/claude/<job>.log` and `logs/claude/latest.log`:

```bash
# 1. Start a new part-modding worker job (prints live tail hint immediately)
.venv/bin/python tools/claude_worker.py run \
    --job <family-slug> \
    --prompt-file scratch/<project>/phase0/turn1_prompt.md \
    --model claude-opus-5-6 \
    --effort high \
    --max-budget-usd 10.0 \
    --allowed-tools "Read,Edit,Write,Glob,Grep,Bash"

# 2. Follow-up / fix pass (OMIT --model/--effort/--allowed-tools — auto-locked from state!)
.venv/bin/python tools/claude_worker.py run \
    --job <family-slug> \
    --resume \
    --prompt-file scratch/<project>/phase0/turn2_prompt.md \
    --max-budget-usd 8.0

# 3. Inspect progress, live stream, or job ledger at any time
tail -f logs/claude/<family-slug>.log        # or: tail -f logs/claude/latest.log
.venv/bin/python tools/claude_worker.py status
.venv/bin/python tools/claude_worker.py tail --job <family-slug> -n 40
```

- **Opus 5.6 Immutable Resume Invariant:** `tools/claude_worker.py` locks `model`, `effort`, and `allowed_tools` in `logs/claude/<job>.state.json` and rejects mismatches on `--resume` (changing tool lists or effort mid-session triggers 400 thinking-block errors).
- **Prompting discipline:** Write outcome-oriented prompts pointing Claude at `scratch/<project>/phase0/ref/ground_truth.md`, `phase0/ref/*.png`, and `phase0/spec.md`; enforce the aesthetic banned-list (no flat single-tone fills, no sharp boxy slabs, no coplanar faces) and anti-over-testing rule (run each render/validation once per meaningful change).
- **Strict staging boundary:** Claude writes approval renders to `scratch/<project>/phase{1,2,3,4}/*.webp`, code to `scratch/<project>/src/`, and heavy `.blend`/bakes/exports strictly under `scratch/<project>/build/` (plus offline plugin builds in `mods/OOPS_Parts/plugin/bin/` without `--deploy`). Claude NEVER edits `mods/OOPS_Parts/GameData/`, live `GameData/`, `saves/`, `.craft`, or commits git.

---

## Non-Negotiable ReStock Quality & Geometry Standards

1. **Live ReStock Calibration (never guess colors or roughness):**
   - Shader: `KSP/Bumped Specular`, `_Color = (1, 1, 1, 1)`, `_SpecColor = (0.7529, 0.7529, 0.7529, 1.0)`, `_Shininess ≈ 0.30` (never plastic `0.55+`).
   - ReStock ceramic off-white: `RGB [189–197, 190–198, 189–197]`, Smoothness Alpha `46–56/255` (never chalky `225+`).
   - Gunmetal / flanges / recessed bay walls: `RGB [78–118, 82–122, 86–128]`, Smoothness Alpha `125–165/255` (brushed streaks, bright edge highlights `~185/255`).
   - Dark Thermal: matte charcoal `RGB [46–56, 50–60, 56–66]`, Alpha `28–42/255`; Bare Metal: brushed `7075-T6` `RGB [164–182, 170–188, 176–194]`, Alpha `120–150/255`.
   - Other Deferred Smoothness Alpha targets: chrome pistons & gold Kapton `185–235`; anodized titanium `55–85` (burnished chamfers `140–160`); matte EPDM rubber & dusty crevices `15–35`.
   - Normal maps (`_NRM.png`): 8-bit RGB OpenGL `+Y` tangent-space (`neutral = (128, 128, 255)`, crisp `R/G ~25–230` relief on panel seams/rivets/bevels) with `t_bump.type = True` in `io_object_mu`.
2. **Anti-Shimmer, Continuous UVs & Axis Proofs:**
   - **Zero Z-fighting:** `>= 2.0 mm` clearance between distinct sub-parts; ZERO coplanar overlapping faces; ZERO floating thin overlay bands (`0.25 mm` stripes/rings).
   - **Continuous vertices + real 2D UV bakes:** Never disconnect every face onto flat swatch cubes (breaks MikkTSpace tangents and causes Deferred specular shimmer). Preserve shared smooth vertices, unwrap non-overlapping 2D UVs, and bake real Cycles AO + surface seams/rivets/stencils onto actual part UVs.
   - **Blender -> `io_object_mu` -> Unity coordinate law:** Blender `(X, Y, Z)` maps to Unity `(X, Z, Y)` (`+Z` Blender = `+Y` Unity up/nose). Radial parts with `node_attach = 0,0,0, 0,0,-1` use **Blender `-Y` -> Unity `-Z` = OUTWARD** and **Blender `+Y` -> Unity `+Z` = INWARD** into parent hull (conformal skirt tuck `+12..22 mm`). Assert attach axis, hinge swing signs, and deploy origins mathematically in `test_kinematics.py` against a live imported ReStock `.mu`.
3. **Architecture & Design Principles:**
   - **Split pure math from `bpy`:** Keep dimensions, kinematics, and clearance assertions in pure-Python `kinematics.py` + `test_kinematics.py` runnable inside `.venv/bin/python` (sandboxed) before invoking Blender.
   - **Stack-node wrap-collar trick (zero bulky spacer drums):** Place `node_stack_top` and `node_stack_bottom` tightly at `Y ≈ 0` (`Z ≈ 0` in Blender) so inline collars add minimal stack height while forged mounting lugs hug the outer diameter (`R = D/2`).
   - **Rigid animated colliders over `ModuleWheelSuspension`:** Prefer static primitive colliders parented to animated transforms with `ModuleAnimateGeneric` (`allowDeployLimit = true`) and `12–16 m/s` crash tolerance where suspension bounce is unwanted.
   - **`B9PartSwitch` consolidation:** Combine orthogonal role, finish, frame, and count variants inside one part via `ModuleB9PartSwitch` with orthogonal material slots (zero `N×M` texture bloat; set `affectDragCubes = false` when custom drag cubes are managed).
   - **Authentic aerospace weathering:** Real flight hardware uses `7075-T6` aluminum, `Ti-6Al-4V` titanium, and `316` stainless — silver chamfer edge-burnishing, `MoS2` dark dry-film lube on hinge pins, subtle straw-gold/blue temper tint near plumes, and dry regolith dust in crevices (never junkyard orange rust).

---

## Verified Toolchain & Technical Gotchas (WSL2 Ubuntu 22.04 + Blender 4.2 LTS)

- **Blender binary:** `/home/schau/.local/bin/blender` -> `~/.local/opt/blender-4.2.9-linux-x64/blender` (`4.2.9 LTS`; never `apt`'s `3.0.1`). Run Blender commands as a single clean command (never chained) after pure-Python tests pass sandboxed.
- **Headless rendering in WSL2:** Always use **Cycles CPU + `OPENIMAGEDENOISE` + `AgX`** (`scene.render.engine = 'CYCLES'`, `cycles.device = 'CPU'`, `cycles.use_denoising = True`). Avoid EEVEE Next headless (no EGL display). Keep studio `view_settings.exposure` around `-0.50` so bright aluminum never clips white.
- **Blender 4.2 API constraints:**
  - Never use deprecated `mesh.use_auto_smooth`. Use smooth polygon shading + `EDGE_SPLIT` (`~32–36°`) on hard CNC metal, and **zero `EDGE_SPLIT`** + `SUBSURF` (level 2) on soft molded rubber.
  - Use Principled BSDF v2 socket names (`"Specular IOR Level"`, `"Coat Weight"`, `"Anisotropic"`), and `ShaderNodeMix` (`data_type = 'RGBA'`).
  - `bmesh.ops.bevel` invalidates face references: run `bmesh.ops.recalc_face_normals` + `bm.normal_update()` before beveling and guard `if f.is_valid:` on face material assignment.
  - Tighten `ShaderNodeBevel` edge-wear masks (`bevel_radius ≈ 0.0032`, `bevel_mask from_min ≈ 0.065`, `pointy_mask from_min ≈ 0.545`) so silver edge wear stays strictly on sharp chamfers.
- **Contact sheets & GIFs without Pillow:** `.venv` does not bundle Pillow; use `/usr/bin/ffmpeg` (`Go-Bold.ttf` / `Go-Mono.ttf`, 2-pass `palettegen`/`paletteuse` for GIFs) and **always set `:expansion=none`** on every `drawtext` filter so `%` characters are never swallowed.
- **VAB Organizer & ModuleManager hygiene:** Target `VABOrganizer` subcategories via explicit `@PART[...]:FINAL` blocks (never `@VABORGANIZER[#key[val]]`, which silently matches `0` parts). Keep `OOPS_PartBadges.dll` source in `mods/OOPS_Patches/part_badges/` so new `GameData/OOPS_Parts/` parts get `[Mod: OOPS Aerospace]` RMB footers automatically.

---

## KSP Mod Packaging, Custom Categories & kRPC Control API

### 1. Canonical `GameData/OOPS_Parts/` Layout
```text
GameData/OOPS_Parts/
├── Parts/<family>/<part_id>.mu                # Exported via io_object_mu (staged in export/ first!)
├── Parts/<family>/<part_id>.cfg               # MODEL { model = ... }, rigid colliders, B9PartSwitch, PartModule
├── Parts/<family>/<family>_<finish>_DIFF.png  # Colocated RGB albedo + Smoothness in Alpha (Deferred-tuned)
├── Parts/<family>/<family>_NRM.png            # Colocated baked OpenGL +Y tangent-space normal map
├── Plugins/OOPS_Parts.dll                     # Optional net472 PartModule (source in mods/OOPS_Parts/plugin/)
└── Patches/OOPS_Parts_VABOrganizer.cfg        # VABOrganizer subcategory + optional CCK suite tag (0% dup)
```
- **Texture colocation rule (`Load(Model)` ground truth):** KSP's `Load(Model)` resolves bare texture names inside `.mu` materials strictly within the **same directory as the `.mu` file** (`Parts/<family>/`), never in a sibling `Textures/` folder. Always colocate default `_DIFF.png`, alternate finish/role `_DIFF.png`, and `_NRM.png` directly beside `<part_id>.mu`, use a plain `MODEL { model = OOPS_Parts/Parts/<family>/<part_id> }` block (no `texture =` remap), and configure `ModuleB9PartSwitch` `TEXTURE` nodes with `currentTexture = <default_diff_stem>` + `baseTransform = <ModelNode>` + `shaderProperty = _MainTex` pointing at `OOPS_Parts/Parts/<family>/<variant_diff_stem>`.
- **Custom category wiring:** Set `category = Ground` / `Utility` / `Aero` / `Payload` (or `none` + single `cck-oops-*` tag for exclusive CCK suites) and assign `VABORGANIZER { organizerSubcategory = ... }` so parts land cleanly with `0` `Misc` and `0%` duplication.
- **Career catalog & Craft Studio:** Verify every exported `.mu` via `.venv/bin/python tools/mu_parser.py --mu <path.mu>` (`0` errors), inspect in Craft Studio (`/studio` / `tools/studio_server.py`), and run `.venv/bin/python tools/parts.py --rebuild "<query>"` after KSP deploy + restart.

### 2. Exposing Custom Parameters to kRPC (`0.8.0`) — Zero Custom RPC Server Needed
kRPC `0.8.0` reflects every KSP PAW field, button, and action group on any `PartModule` (stock or custom C#) natively via `part.modules`:
- **Tier 1 — Stock `ModuleAnimateGeneric` (`allowDeployLimit = true`):** Controllable from Python with zero C# via `mod.set_field_float("Deploy Limit", value)` + `mod.trigger_event("Deploy")` / `vessel.control.gear = True`.
- **Tier 2 — Custom `net472` `PartModule` (`OOPS_Parts.dll`, compiled via `mods/OOPS_Parts/plugin/build.sh`):** Decorate fields/methods with `[KSPField(guiActive = true, guiActiveEditor = true, isPersistant = true)]` + `[UI_FloatRange(...)]`, `[KSPEvent(guiActive = true)]`, and `[KSPAction]`. kRPC drives them natively via `mod.get_field(...)`, `mod.set_field_float(...)`, `mod.trigger_event(...)`, and `mod.set_action(...)`. Keep mission wrappers as thin discrete triggers (respecting `AGENTS.md` Rule 2).
