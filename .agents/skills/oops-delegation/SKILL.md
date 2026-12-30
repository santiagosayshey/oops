---
name: oops-delegation
description: >-
  OOPS 6-stage subagent-first mission pipeline and specialist briefs. Load before any mission and
  for flight log forensics, mod/part audits, archive surveys, or multi-file FSW/tools work.
---

# OOPS Mission Pipeline & Specialist Playbook

> **Repeat-LKO Fast-Path:** Repeat LKO resupply or crew-rotation sorties on a qualified craft skip Stage 2 (`Craft Blueprint`) and keep Stage 1 (`Recon`) minimal (contract, target orbit, Snacks check only).

## 6-Stage Mission Pipeline

| Stage | Owner & Role | Inputs | Exit Criteria |
|---|---|---|---|
| **1. Recon** | `research` — `Mission Recon` | Goal, contracts, target, `--window`, last `1–2` reports | `scratch/<slug>_recon.md` (geometry/Δv, parts/LV cap, payload check, prior lessons, APIs) |
| **2. Craft Blueprint *(opt-in)*** | `self` — `Craft Blueprint Author` | Constraints, Recon file *(ask operator yes/no first)* | `docs/blueprints/<id>.json`, `0` `.mu` fallbacks, clean `--inspect-draft <id>` |
| **3. Mission Author** | `self` — `Mission Author` | Profile, Recon file, frozen `.craft` (`--parts`) | Thin linear `missions/<slug>/<script>.py`, **`fsw/` read-only**, `MissionContract` + `phases.py`, `lint.py` `0/0` |
| **4. Pre-Flight Auditor** | `research` — `Pre-Flight Auditor` | Script(s), frozen `.craft` (`--parts`), Recon file, last `1–2` reports | `scratch/<slug>_audit.md` returns `GO` (all blockers fixed and re-verified) |
| **5. Rollout Briefing** | Main Orchestrator | Verified TWR/Δv, `GO` audit, `wait_for_player` list | Operator sign-off on TWR/Δv, handover checkpoints, and rollout `GO` |
| **6. Post-Flight Debrief & Commit** | Main + `self` — `Flight Debrief Analyst` | `missions/<slug>/logs/*.{log,jsonl}`, notes, diff | `<= 60`-line `report.md`, root causes fixed + audited, `HANDOFF.md`, `lint.py` `0/0`, clean commit |

## Non-Mission Delegation

| Task | Action | Subagent Type & Role |
|---|---|---|
| Flight log post-mortem (`logs/latest.log` + `fsw/*.py`) | **Delegate** | `research` — `Flight Log Investigator` |
| Screenshot / render inspection | **Delegate** | `research` — `Photo Analyst` (`photo-analyst` skill) |
| Post-CKAN mod/part/tech audit (`tools/parts.py`, `MODS.md`) | **Delegate** | `self` — `Mod & Part Auditor` |
| Surveying `>= 3` archived missions or deep research | **Delegate** | `research` — `Codebase Researcher` |
| Multi-file `fsw/`, `tools/`, or `mc/` implementation | **Delegate** | `self` — `FSW Implementer` |
| Alignment, single `status.py`/`inspect_craft.py`, `<= 5`-line fixes, live ops, `HANDOFF.md`, git | **Direct** | Main Orchestrator |

- **`report.md` archive sentinel (`tools/missions.py`):** Per-mission folders (`missions/<slug>/<script>.py`) stay **Active** until Stage 6 writes `missions/<slug>/report.md`, archiving the folder in place (no file moves; skipped by `lint.py`, excluded from active `session_brief.py`, Archived tab in MC V5). Legacy `missions/archive/<name>.py` stays archived.

## File-Based Handoffs & Return Contract

- **Blackboard (pass-by-reference):** Subagents write full, uncompressed specs, tables, audits, and forensics to `scratch/<topic>.md` and return a plain-English takeaway plus the file path; downstream subagents read that file directly. Ban noise (raw diffs, full stdout, restated prompts); never drop real blockers or metrics.
- **Implementers vs Auditors:** Implementers return modified paths, key metrics, verification pass/fail, and open checkpoints. Auditors/Investigators write full findings to `scratch/<topic>.md` and return a plain-English takeaway, every blocker/finding (`file:line` -> issue -> fix), and the file path.
- **FSW codemap:** Stage 3 (`Mission Author`), Stage 4 (`Pre-Flight Auditor`), and FSW subagents must run `.venv/bin/python tools/session_brief.py --fsw` for the authoritative FSW API codemap, invariants, and `_CANONICAL_MISSIONS`.

## Stage & Specialist Briefs

### Stage 1: `Mission Recon` (`research`)
- **Interplanetary `--window` gate (Main, pre-Stage 3):** Have the operator load an idle LKO vessel (`Hestia 1`/`Hestia 2`) and run `.venv/bin/python tools/status.py --window <Body>` to lock departure `Y/D`, `+days`, `Δv`, and `Hestia 1` Snacks runway before Stage 3.
- **Write to `scratch/<slug>_recon.md`:**
  1. Target/SOI geometry, Δv budget (transfer, capture, landing/ascent, return), and contract terms.
  2. Unlocked parts & LV cap (`docs/reference/fleet.md`, `fsw/specs.py`).
  3. Last `1–2` reports (`tools.missions.list_mission_reports()`: `missions/*/report.md`, `missions/archive/reports/*.md`) for same craft/LV (calibrated constants, anomalies, follow-ups).
  4. Verify every planned autopilot/telemetry call against `GameData/kRPC/*.json` and `fsw/`, pick closest `_CANONICAL_MISSIONS` reference, and flag non-standard MechJeb ops needing `fsw/` Δv/UT/SOI guards.
  5. **Payload reconciliation:** List every mounted science instrument & SCANsat scanner (`inspect_craft.py --parts`), verify `biomeMask`/`situationMask` and save status, and specify which to run (`phases.do_science`, `sweep_orbital_science`, `craft.start_scansat`) vs complete/out of zone.

### Stage 2: `Craft Blueprint Author` (`self`) — Operator Yes/No First
- **Opt-in gate:** Ask operator yes/no first; if no, give a VAB/SPH checklist and skip to Stage 3.
- **Require:** Verify `UNLOCKED` parts (`tools/parts.py`) + `CoMOffset` (`logs/studio_part_index.json`); author `docs/blueprints/<id>.json` (reference drafts: `daedalus_1.json`, `helios_2.json`, `iris_deep_tdrs.json`) with inline snapping, radial `pos3d`/`rot3d_deg`/`rot3d_deg_r`/`mirror_x`, PAW tweaks; pass **`0` `.mu` fallbacks** (`tools/mu_parser.py --test-draft docs/blueprints/<id>.json`) and clean 3D/aero audit (`tools/studio_server.py --inspect-draft <id>`).

### Stage 3: `Mission Author` (`self`) — Read-Only on `fsw/`
- **Pass:** Profile, `scratch/<slug>_recon.md`, checkpoints, frozen `.craft` name (runs `tools/inspect_craft.py "<name>" --parts`).
- **Require:**
  - Run `.venv/bin/python tools/session_brief.py --fsw` first; stay **read-only on `fsw/`** (flag genuine gaps for operator approval instead of editing `fsw/`).
  - Declare `CONTRACT = MissionContract(...)` (`fsw/specs.py`) over `fsw/phases.py`; linear script, no private `def _*(` helpers or redundant `require_vessel(...)` (`verify_contract` + `arm_stage` suffices).
  - Use **`2–3x` nominal** `max_dv_ms` on complex interplanetary/Lambert/plane-change burns; omit tight `max_dv_ms` and arbitrary `max_wait_s` on routine same-SOI apsis burns.
  - Use `copies=2` dual-stack science (`2× ScienceBox`) on lab-bound crewed returns; bespoke payloads keep `set_control_from("<pod_name>")`, `activate_engines()` outside carrier guards, and `abort(...)`/re-validating loops (never `hand_over()` fall-through).
  - Pass `.venv/bin/python tools/lint.py` (`0/0`); return paths, LOC, steps, `wait_for_player` list, `lint.py` status, and open checkpoints.

### Stage 4: `Pre-Flight Auditor` (`research`)
- **Pre-condition:** Frozen VAB/SPH `.craft` save (root part, staging, crew). Pass script(s), frozen `.craft` name (`inspect_craft.py "<name>" --parts`), and `scratch/<slug>_recon.md`.
- **Write to `scratch/<slug>_audit.md` (run `tools/session_brief.py --fsw`):**
  - **Prior reports:** Confirm last `1–2` craft/LV follow-ups, calibrated constants, and failure modes are addressed.
  - **Simplicity `NO-GO`:** Unapproved `fsw/` edits, private `def _*(` helpers (unless justified pure callback), speculative recovery trees, raw MechJeb bypasses (`_guarded_node_burn`, manual loops), `> 300`-LOC bloat, or automating 10-second chores.
  - **Hardware & Δv `NO-GO`:** `MissionContract` vs `.craft` (`lint.py` `0/0`), stage order (`bottom -> top`) & `stop_at`, `inspect_craft.py` `(m_wet - m_dry)` per ascent/transfer stage vs `--parts` tank prop AND Stage 1 Tsiolkovsky (**`> 5%` mismatch = `NO-GO`**).
  - **Docked stack & launch:** Docking crossfeed off, `set_control_from("<pod_name>")` (not root), control-before-decouple, child `activate_engines()` outside carrier guards, `verify_contract` + `arm_stage`, `les_alt_km`, fairing alt, LV cap (`docs/reference/fleet.md`), TWR, CryoTanks eclipse EC, zero-debris, crewed `Abort Group (LES): OK`.
  - **Payload reconciliation `NO-GO`:** Any mounted science instrument or SCANsat scanner in `--parts` silently omitted from `phases.do_science`/`sweep_orbital_science`/`craft.start_scansat` = **`NO-GO`**.
  - **API, guards & reentry `NO-GO`:** Verified kRPC/MechJeb/FSW signatures; `fsw/` guards on interplanetary/solar/hyperbolic/target-vessel ops; flag **tight `max_dv_ms`** or arbitrary `max_wait_s` on routine apsis burns (expect `2–3x` on complex burns); `copies=2` on lab-bound crewed returns; `sm_sep_bias_deg` via `fsw/specs.py`; **zero `hand_over()` fall-through**; explicit `wait_for_player` list (no back-to-back prompts).
  - Return `GO` or numbered `BLOCKERS`/`RISKS` (`file:line`) + `scratch/<slug>_audit.md`; resolve all blockers and re-verify `GO` before Stage 5.

### Stage 6: `Post-Flight Debrief, Report, Root-Cause Fix & Commit Gate`
All 4 gates must pass before closing a mission or starting the next:
1. **Report (`self` — `Flight Debrief Analyst`):** Pass slug, `missions/<slug>/logs/*.{log,jsonl}`, and notes. Writes **`<= 60`-line** `missions/<slug>/report.md` (archives folder): **Outcome & Cost**, **Planned vs Actual Δv**, **Anomalies & Workarounds** (UT + root cause), **Calibrated Constants & Follow-ups**, and **FSW/Mission/Pipeline Refinements** (**`None` is valid and encouraged when clean**).
2. **Deterministic root-cause fix loop:**
   - **(a)** List all anomalies, FSW seams, lint gaps, and VAB items up front.
   - **(b)** Parallel `research` (`Flight Log Investigator`, **`High`**) — one per issue — writing forensics to `scratch/`.
   - **(c)** Resolve one topic at a time with the operator.
   - **(d)** Isolated `self` Implementer (`Workspace: "share"`, **`High`**) -> independent `research` Auditor (**`High`**) -> integrate & commit to `main` (or record approved VAB items in `HANDOFF.md`).
   - **Mandatory Anti-Bandaid Auditor Gate:** Reject any post-flight bug fix unless it (1) lives at the **lowest shared `fsw/` default** (no mission-only kwarg workarounds unless hardware-specific), and (2) adds an **executable regression test (`tests/`) or `tools/lint.py` rule** that fails without the fix.
3. **Archive & commit:** `report.md` archives per-mission folders in place (move legacy flat scripts to `missions/archive/`). Update `_CANONICAL_MISSIONS` in `tools/session_brief.py` if needed, update `HANDOFF.md`, pass `tools/lint.py` (`0/0`), verify clean `git status`, and commit.
4. **Report cap:** Confirm `missions/<slug>/report.md` is `<= 60` lines.

### Non-Mission: `Flight Log Investigator` (`research`)
- **Pass:** Symptom/event, `/home/schau/code/ksp/logs/latest.log` (or `missions/<slug>/logs/*.log`), relevant `fsw/*.py`.
- **Require:** Write timeline (timestamps + telemetry), root cause, and smallest targeted fix to `scratch/<topic>.md`; return plain-English takeaway + file path.

### Non-Mission: `Mod & Part Auditor` (`self`)
- **Pass:** Installed mods, banked science, tech priorities.
- **Require:** Run `tools/export_mods.py` (if requested) and `tools/parts.py` (`--unlocked`, `--next`, `--node`); write full tables to `scratch/<topic>.md` and return decision summary + file path.
