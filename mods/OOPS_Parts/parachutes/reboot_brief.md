# Parachute Reboot Brief (ReStock-Calibrated + Headless `claude-opus-5-6`)

## 1. Live VAB & Flight Failure Findings (Ground Truth)
1. **Flickering / Shimmering Texture (inside bay & underside in VAB/Deferred):**
   - Likely coplanar overlapping faces (inner bay wall vs outer shell, flush door vs stiffener ribs, zero-clearance pockets), overlapping baked UV islands, or normal-map channel encoding mismatch vs KSP `KSP/Bumped Specular` (`Deferred`). Audit against working `RHF` (`mods/OOPS_Parts/fairings/`) and `AF-50` (`mods/OOPS_Parts/flaps/`) bake scripts.
2. **Colors & Surface Detail Off vs ReStock ("flat and one note"):**
   - Previous pass invented flat procedural colors without sampling live `ReStock` assets.
   - Live references in `/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData/ReStock/Assets/Utility/`:
     - `restock-parachutes-1.dds` & `restock-parachutes-1-n.dds` (convert to PNG in `mods/OOPS_Parts/parachutes/ref/` so `claude-opus-5-6` can read & inspect them with native vision!).
     - `restock-parachute-radial-1.mu`, `restock-parachute-drogue-radial-1.mu`, `restock-parachute-125-1.mu` (inspect exact mesh bounding boxes, attach faces, `_SpecColor`/`_Shininess`, and import `restock-parachute-radial-1.mu` + a ReStock tank into the Blender Cycles parity render so ReStock match is proven side-by-side!).
   - Must have genuine ReStock craftsmanship: warm ceramic off-white, subtle multi-tone panel seams, recessed access frames, micro-fasteners/rivets, crisp aerospace stencils/stripes, AO crevice wear, and role color accents (**Blue** = Main, **Orange** = Drogue, **Yellow/Black** = Drag).
3. **Radial Geometry Too Blocky / Sharp + Wrong Attach Side:**
   - Live `parachuteMk2-R.cfg` uses `node_attach = 0.0, 0.0, 0.0, 0.0, 0.0, -1.0`. Measure live `restock-parachute-radial-1.mu` via `tools/mu_parser.py` to lock exact Blender-to-Unity attach axis sign (`100%` verified before exporting).
   - Replace the stark sharp-edged chamfered slab with a **sleek, subtly curved, aerodynamic ReStock-grade conformal housing** (smooth organic curvature & soft beveled fillets — slim and low-profile, NOT a bulky teardrop and NOT a sharp box).
4. **Inline Chute Exited the Wrong Side (`PRS-MI12`):**
   - Flight test confirmed the inline riser/canopy exited on the side OPPOSITE the open hatch compartment. Audit exact Blender `(X,Y,Z)` -> `io_object_mu` -> Unity `(X,Z,Y)` transforms on `HatchPivot_L/R` vs `CanopyRoot` / `RiserLines` so the riser physically emerges straight out of the ACTUAL open bay mouth.
5. **VAB Roster Bloat (`5` Identical Radials) -> Consolidate with `B9PartSwitch`:**
   - Operator wants consolidated Main (Blue) / Drogue (Orange) / Drag (Yellow-Black) variants via `B9PartSwitch` instead of `8` look-alike parts!
   - **Verify first in `B9PartSwitch.dll` + `Assembly-CSharp.dll`:** Can `B9PartSwitch` switch `ModuleParachute` (or unified `ModuleOOPSParachute : ModuleParachute` with `[KSPField] bool groundOnly`) role fields (`minAirPressureToOpen`, `chuteMaxTemp`, `machHeatMultBase`, `autoCutSpeed`, `groundOnly`), canopy mesh/transform, housing trim color (Blue/Orange/Yellow), AND `DRAG_CUBE`s cleanly?
   - Target `3–4` ultra-distinct parts (`0.625 m` Inline, `1.25 m` Inline [Main Blue / Drogue Orange], Compact Curved Radial [Main Blue / Drogue Orange / Drag Yellow], Heavy Curved Radial [Main Blue / Drogue Orange / Drag Yellow]) if `B9PartSwitch` supports it cleanly (otherwise minimal color-coded roster).
6. **Live Flight Bug in `OOPSCanopyCollapseGhost.cs` (Observed in `20261223200608_1.jpg`):**
   - Photo Analyst verified: while the craft rested motionless (`0.0 m/s`, `Situation: Landed`, `MET T+3:26`) with Stage 1's chute icon RED (`CUT`), the canopy remained fully inflated vertically overhead!
   - Fix `OOPSCanopyCollapseGhost.cs` & `ModuleOOPSParachuteHousing.cs` (verify raycast layers incl. KSC pad buildings/grate, bone/transform collapse descent, alpha fade-out, and guaranteed destruction — never hang frozen upright after `CUT`!). Note: the Disk-Gap-Band canopy shape/pattern itself looked great in flight; keep our approved canopies!

## 2. Headless `claude-opus-5-6` Protocol (Verified on `Claude Code 2.1.357`)
- **Exact model ID:** `claude-opus-5-6` (1M context, 128K output, always-on adaptive thinking; use `--effort high` or `--effort xhigh` for 3D modeling/look-dev).
- **Exact command shape (prefix-matchable for auto-approval — NO shell vars, NO `$(...)`, NO `&&`/`;`, `BypassSandbox: true`):**
  - First turn:
    `claude -p "<prompt>" --model claude-opus-5-6 --effort high --output-format json --allowedTools "Read,Edit,Write,Glob,Grep,Bash"`
  - Follow-up turns (capture literal `session_id` from JSON result):
    `claude --resume <literal-session-id> -p "<prompt>" --model claude-opus-5-6 --effort high --output-format json --allowedTools "Read,Edit,Write,Glob,Grep,Bash"`
- **CRITICAL Opus 5.6 Invariant:** Keep `--model`, `--effort`, and `--allowedTools` **100% identical** across every `--resume` call (changing tool lists/system instructions mid-session triggers a 400 `"bound to a different conversation"` error).
- **Opus 5.6 Prompting Best Practices:**
  1. **Goal & outcome-based prompts** (not micro-managed step-by-step Blender commands).
  2. **Dense visual & technical source material:** Tell Opus 5.6 to `Read` the converted live `ReStock` `.dds` PNGs, `ksp-part-modding/SKILL.md`, `RHF`/`Mk3 Lander Can` working material/bake scripts, and its own Cycles renders to visually self-critique via its native vision!
  3. **Explicit aesthetic banned-list:** Ban flat single-tone fills, sharp un-filleted boxy slabs, coplanar faces, uncalibrated colors, and floating/ungrounded details.
  4. **Anti-over-testing guardrail:** Instruct Opus 5.6 to run each render/validation script once per meaningful change (no recursive re-benchmarking loops).
  5. **Strict workspace scope for Claude:** Only edit inside `mods/OOPS_Parts/parachutes/` (EXCLUDING `preview/`) and `mods/OOPS_Parts/plugin/` — never touch live `/mnt/c/.../GameData/`, `persistent.sfs`, `.craft`, or `RealChute`.

## 3. Mandatory Independent Coordinator Verification Before Escalating to Main
1. `test_kinematics.py` PASS (`0` collisions, `0` coplanar overlaps, verified radial attach face matching `restock-parachute-radial-1.mu`, verified inline exit matching open bay mouth).
2. Independent `Photo Analyst` (`research`) PASS on side-by-side **ReStock parity look-dev renders** (showing curved radial + inline pods right next to real imported `restock-parachute-radial-1.mu` & ReStock tank, plus Blue/Orange/Yellow role variants and saturated sapphire LEDs).
3. Exported `.mu` passes `tools/mu_parser.py` (`0` errors, verified normal map encoding matching `RHF`/`AF-50`, verified `B9PartSwitch` transforms/subtypes, verified `Icon_Hidden` on canopies/bones) AND visual sanity check in Craft Studio (`/studio` or Three.js `.mu` render check!).
4. Fixed `OOPSCanopyCollapseGhost.cs` + consolidated `ModuleOOPSParachute` compiled cleanly (`0/0` warnings/errors) and `tools/lint.py` `0/0`.
