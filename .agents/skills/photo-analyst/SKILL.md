---
name: photo-analyst
description: >-
  Delegates any image or screenshot inspection (.png, .jpg, .jpeg, .webp) to a
  research ("Photo Analyst") subagent instead of calling read_file on images
  directly in the main conversation. Load whenever KSP screenshots, Blender
  renders, or UI captures need visual inspection.
---

# Photo Analyst Delegation

Never call `read_file` directly on image files (`.png`, `.jpg`, `.jpeg`, `.webp`) from the main orchestrator conversation. Always delegate visual inspection to a `research` subagent with role `Photo Analyst`.

## Why

Raw image payloads remain in conversation history and are re-sent and re-encoded on every subsequent turn until compaction, adding sustained turn-latency drag and context bloat. Isolating image reads inside a `research` subagent drops the raw image tokens as soon as the subagent exits, keeping only the distilled text findings in the main session.

## Rules

1. **Always delegate:** Invoke `invoke_subagent(TypeName="research", Role="Photo Analyst", Prompt=...)` for single or multi-image inspection (KSP screenshots, VAB/SPH captures, Blender look-dev renders, UI dialogs).
2. **Batch related images:** Pass all image paths for a single event or comparison in one `Photo Analyst` call so the subagent reads them in parallel and returns one consolidated report.
3. **Never ask for speculation:** Ask concrete, observable visual questions; distinguish what is clearly visible from what is obscured or unreadable.
4. **One visual review home:** Mod concept/phase approval images live solely in `scratch/<project>/phase{0..4}/*.webp` (never copy into `mods/` or leave in `.gemini/`).

## `Photo Analyst` (`research`) Brief Template

```text
Inspect the following image file(s) using `read_file` (in parallel if multiple):
- <absolute path 1>
- <absolute path 2>

Resolution guidance (`ImageOptions.MediaResolution`):
- Use `"medium"` for general framing, attitude, runway/terrain alignment, chute/gear/airbrake state, and gross geometry checks.
- Use `"high"` only when reading small KSP UI/telemetry text (navball, PAW, MechJeb/KER windows, altimeter, warning banners) or inspecting fine part seams/clipping.

Visual questions to verify:
1. <e.g., Aircraft attitude, runway centerline alignment, height above ground, and landing gear state>
2. <e.g., Drag chute, airbrake, cargo/service bay, or solar panel deployment and clearance>
3. <e.g., Visible KSP UI telemetry, navball mode/heading, warnings, or PAW settings>
4. <e.g., Any visible part clipping, structural damage, asymmetry, or texture/seam defects>

Return format (strict):
- Concise structured bullets, observed facts only, <= 15 lines total, zero prose padding.
- Group by filename only when inspecting multiple images.
- State explicitly if a requested detail is off-frame, obscured, or too low-resolution to read.
```
