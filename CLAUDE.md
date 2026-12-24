# OOPS Engineering Rules for Claude Workers

Headless specialist instructions for `/home/schau/code/ksp` (hardcore KSP 1.12.5 career save with custom `OOPS_Parts` native `.mu` hardware). Read the task prompt and any referenced `ref/ground_truth.md` or `spec.md` before editing.

## 1. Exact Toolchain & Paths
- **Repo root:** `/home/schau/code/ksp`
- **Python venv:** `.venv/bin/python` (stdlib + project deps; no Pillow — compose contact sheets & 2-pass `palettegen`/`paletteuse` GIFs via `/usr/bin/ffmpeg` and always set `:expansion=none` on every `drawtext` filter).
- **Blender `4.2.9 LTS`:** `/home/schau/.local/bin/blender` (never system `apt` Blender `3.0.1`). Run `--background --python-exit-code 1 --python <script> -- ...`.
  - Headless WSL2 rendering MUST use **Cycles CPU + `OPENIMAGEDENOISE` + `AgX`** (never EEVEE Next — no EGL display).
  - Never use deprecated `mesh.use_auto_smooth`. Use smooth shading + `EDGE_SPLIT` (`~32–36°`) on hard CNC metal, `SUBSURF` + zero `EDGE_SPLIT` on soft molded rubber.
  - Principled BSDF v2 socket names (`"Specular IOR Level"`, `"Coat Weight"`, `"Anisotropic"`), `ShaderNodeMix` (`data_type='RGBA'`), and `if f.is_valid:` after `bmesh.ops.bevel` (after `recalc_face_normals` + `bm.normal_update()`).
- **KSP root (READ-ONLY reference):** `/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program`
- **Live ReStock assets (READ-ONLY reference):** `<KSP>/GameData/ReStock/Assets/` (`.dds` textures + `.mu` reference models).
- **C# Plugin compile (offline only):** `mods/OOPS_Parts/plugin/build.sh` (**NEVER** pass `--deploy`).
- **Verification CLIs:**
  - `.venv/bin/python tools/mu_parser.py --mu <path.mu>` — verify `.mu` hierarchy, meshes, materials, textures, animations (`0` errors).
  - `.venv/bin/python tools/studio_server.py --self-test` / `--inspect-craft "<SPH|VAB>/<name>"`
  - `.venv/bin/python tools/parts.py "<query>"`
  - `.venv/bin/python tools/lint.py` — must pass `0` errors / `0` warnings.

## 2. Default ReStock Visual & Geometry Parity Standard (Non-Negotiable)
Every custom `OOPS_Parts` family must visually pass as native **ReStock** flight hardware under KSP `Deferred`:

1. **Live ReStock reference calibration first:**
   - Extract and inspect live sibling ReStock `.dds` textures (v-flipped RGB albedo, extracted Smoothness alpha, DXT5nm-decoded OpenGL RGB normal map) into `scratch/<project>/phase0/ref/` via `Read` (native vision), and inspect live sibling ReStock `.mu` bounds, attach axes, and shader properties via `tools/mu_parser.py --mu` + `io_object_mu.import_mu`.
   - **`KSP/Bumped Specular` targets:** `_Color = (1, 1, 1, 1)`, `_SpecColor = (0.7529, 0.7529, 0.7529, 1.0)`, `_Shininess ≈ 0.30` (never plastic `0.55+`).
   - **Measured ReStock palette & Deferred Smoothness Alpha (`0–255`):**
     - Warm ceramic off-white: `RGB [189–197, 190–198, 189–197]`, Alpha `46–56` (never chalky `225+`).
     - Gunmetal / flanges / recessed bays: `RGB [78–118, 82–122, 86–128]`, Alpha `125–165` (brushed streaks, edge wear `~185`).
     - Dark Thermal finish: matte sintered charcoal `RGB [46–56, 50–60, 56–66]`, Alpha `28–42`; blackened Ti-6Al-4V hardware Alpha `70–95`.
     - Bare Metal finish: brushed `7075-T6` aluminum `RGB [164–182, 170–188, 176–194]`, Alpha `120–150`.
     - Chrome pistons / gold Kapton: Alpha `185–235`; matte rubber / crevices: Alpha `15–35`.
   - **Normal maps (`_NRM.png`):** 8-bit RGB OpenGL `+Y` tangent-space (`neutral = (128, 128, 255)`, crisp grooves/rivets/bevels spanning `R/G ~25–230`), with `t_bump.type = True` in `io_object_mu`.
2. **Geometry, surface detail & anti-shimmer law:**
   - Sculpt curved aerodynamic profiles, soft beveled fillets, recessed access frames, panel seams, micro-fasteners/bolt circles, crisp aerospace stencils, subtle AO crevice wear, and finish-matched backplates/trim rings. Ban flat single-tone fills and sharp un-filleted boxy slabs.
   - **Zero Z-fighting:** Maintain `>= 2.0 mm` clearance between distinct sub-parts. ZERO coplanar overlapping faces and ZERO floating thin overlay strips (`0.25 mm` rings/bands).
   - **Continuous vertices + real 2D UV bakes:** Preserve shared smooth vertices (never disconnect every face onto flat swatch cubes — that destroys MikkTSpace tangents and causes Deferred specular shimmer). Unwrap clean non-overlapping 2D UVs and bake real Cycles AO + surface detail directly onto part UVs.
3. **Exact Blender -> `io_object_mu` -> Unity coordinate law:**
   - Blender `(X, Y, Z)` exports to Unity `(X, Z, Y)` (`+Z` Blender = `+Y` Unity up/nose).
   - For radial parts with `node_attach = 0, 0, 0, 0, 0, -1`: **Blender `-Y` -> Unity `-Z` = OUTWARD** (doors, dome, bay mouth, LED face `-Y`); **Blender `+Y` -> Unity `+Z` = INWARD** into parent hull (conformal skirt tucks `+12..22 mm` into `+Y` so curved tanks have zero floating corners). Verify axis signs, attach bounds, and deploy hinge directions against a live imported ReStock `.mu` and assert them in `test_kinematics.py`.
4. **`B9PartSwitch` consolidation & texture colocation:**
   - Consolidate look-alike role/finish/style variants into clean `ModuleB9PartSwitch` switchers using orthogonal material slots (avoiding `N×M` texture explosion). Set `affectDragCubes = false` whenever custom drag cubes are managed.
   - Colocate all `_DIFF.png` and `_NRM.png` textures in the **exact same folder** as the `.mu` files (bare texture names inside `.mu`, plain `MODEL { model = ... }`, no sibling `Textures/` folder).
5. **Mandatory `.mu` round-trip ReStock parity render:**
   - Split pure math (`kinematics.py` + `test_kinematics.py`, runnable offline under `.venv/bin/python` with `0` collisions / `0` coplanar overlaps) from `bpy`.
   - Re-import exported `.mu` files via `io_object_mu.import_mu` and render them **side-by-side next to live imported ReStock `.mu` parts** in Cycles, then visually inspect the PNGs via `Read` before finishing.

## 3. Execution Discipline & Anti-Over-Testing
- Run each test, build, or render script **once per meaningful change** — do not loop on redundant re-renders, speculative micro-benchmarks, or unrequested refactors.
- Inspect every generated contact sheet / parity render via `Read` to verify silhouette, colors, seams, clearances, and labels, then stop cleanly once exit criteria are satisfied.
- Zero `print()` in `fsw/` or `missions/`. Keep any touched Python files clean under `.venv/bin/python tools/lint.py` (`0/0`).

## 4. Hard Boundaries (NEVER Violate)
- **NEVER** create, modify, copy into, or delete files under `/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData/`, `saves/`, or `.craft` files.
- **NEVER** run `mods/OOPS_Parts/plugin/build.sh --deploy`.
- **NEVER** run `git commit`, `git push`, `git reset`, `git checkout --`, or other mutating git commands.
- Write approval renders directly to `scratch/<project>/phase{1,2,3,4}/*.webp` (and ping-pong `.gif`), keep active Python builders in `scratch/<project>/src/`, and stage `.blend`/bake caches and exported `.mu`/`.cfg`/`_DIFF.png`/`_NRM.png` strictly inside `scratch/<project>/build/` (C# builds stay in `mods/OOPS_Parts/plugin/bin/`). NEVER write renders, scratch, or unapproved exports into `mods/OOPS_Parts/GameData/`. The Main Orchestrator copies only the approved KSP mod files to `mods/OOPS_Parts/GameData/OOPS_Parts/` and live `GameData/OOPS_Parts/` after independent QA passes.
