---
name: oops-delegation
description: >-
  Orchestrator playbook and brief templates for delegating heavy reads, log forensics,
  mod/part audits, mission/FSW implementation, and Hardcore pre-flight audits to
  isolated subagents so the main session stays lean and avoids context rot.
---

# OOPS Orchestrator & Specialist Subagent Playbook

The main conversation is the **Flight Director / Orchestrator**: it talks with the operator,
owns architecture/mission decisions, runs quick live checks (`tools/status.py`,
`tools/inspect_craft.py`), handles small edits (`HANDOFF.md`, one-line tweaks), and commits.

Offload **context-heavy work** to isolated subagents (`research` or `self`) so raw logs,
large part tables, and full-file implementation reads evaporate when the subagent finishes.

## When to Delegate vs. Act Directly

| Task | Action | Subagent Type & Role |
|---|---|---|
| Flight log post-mortem (`logs/latest.log` + `fsw/*.py`) | **Delegate** | `research` — `Flight Log Investigator` |
| Post-CKAN mod/part/tech-tree audit (`tools/parts.py`, `MODS.md`) | **Delegate** | `self` — `Mod & Part Auditor` |
| Surveying `>= 3` archived missions or deep codebase research | **Delegate** | `research` — `Codebase Researcher` |
| New full mission script (`missions/*.py`) or multi-file `fsw/`/`tools/` work | **Delegate** | `self` — `Mission Author` / `FSW Implementer` |
| Pre-launch audit of a Hardcore crewed/interplanetary/aircraft mission | **Delegate** | `research` — `Pre-Flight Auditor` |
| New Craft Studio 3D draft blueprint (`docs/blueprints/*.json`) | **Delegate** | `self` — `Draft Blueprint Author` |
| Single `status.py` (`--save`/`--log 20`/`--events`), `inspect_craft.py`, small edits, live flight ops, `HANDOFF.md`, git | **Direct** | Main orchestrator |

> **Enforcement:** `.agents/hooks/compaction_alert.py` monitors single-turn context growth.
> If a main-session turn adds `>= 35k` tokens without invoking a subagent, it flags a
> `[CONTEXT SPIKE]` banner on the next turn.

## Subagent Return Structure (Lean Without Dropping Findings)

Every subagent return message is injected verbatim into the main session's `System messages`.
Instead of a rigid word/line cap that could truncate real findings, enforce structure by role:
- **Ban noise, never findings:** Never paste raw diffs, full lint/build/test stdout, directory listings, or restated prompt background. Never drop a real bug, blocker, or critical metric just to look shorter.
- **Implementers / Fixers** (`Mission Author`, `FSW Implementer`, `Draft Blueprint Author`): Work lives on disk — return a compact status block only (modified file paths, key metrics, verification pass/fail, and open operator checkpoints).
- **Auditors / Investigators** (`Pre-Flight Auditor`, `Flight Log Investigator`, `Mod & Part Auditor`, `Codebase Researcher`): Include every real blocker/finding in tight structured bullets (`file:line` -> issue -> fix) without prose padding.
- **Disk spillover for large deliverables:** If a research timeline, multi-mod part table, or forensic log analysis genuinely needs `> ~60` lines, write the full report to `scratch/<topic>.md` (or `reports/`) and return an executive summary + file path.

## Brief Templates (Always Pass Ground Truth, Never Vibes)

Every subagent starts with a clean window (and `self` gets `SessionStart`'s FSW codemap
automatically). Include exact file paths, constraints, and expected return format:

### 1. `Flight Log Investigator` (`research`)
- **Pass:** Exact symptom/incident, path `/home/schau/code/ksp/logs/latest.log`, relevant `fsw/*.py` file(s) to read in full.
- **Ask for:** Chronological timeline (timestamps + key telemetry lines), confirmed root cause, and smallest targeted fix (<= 20 lines).

### 2. `Mod & Part Auditor` (`self`)
- **Pass:** Installed mod list, current banked science, user tech priorities.
- **Ask for:** Run `.venv/bin/python tools/export_mods.py` (if requested) and `.venv/bin/python tools/parts.py` queries (`--unlocked`, `--next`, `--node`, part searches); return a concise markdown decision table of notable new parts, tech node costs, and any subassembly/craft implications.

### 3. `Mission Author` / `FSW Implementer` (`self`)
- **Pass:**
  1. Exact mission profile / design decisions already approved by the user.
  2. Exact craft staging table & Δv/TWR output from `tools/inspect_craft.py`.
  3. Exact canonical Gen-2 reference mission to read (`hestia_exp_4.py`, `hermes_3.py`, `cadmus_minmus.py`, `vigilance_1.py`, or `athena_ft_2.py`) and any specific `fsw/*.py` module(s) to read in full.
  4. Hard requirement: follow `AGENTS.md` Rules 1–9 and run `.venv/bin/python tools/lint.py` until `0` errors / `0` warnings.
- **Ask for:** Created/modified file paths, step list, `lint.py` output, and any open operator checkpoints.

### 4. `Pre-Flight Auditor` (`research`)
- **Pre-condition (VAB/SPH freeze):** Confirm the operator has finished final VAB/SPH saves (root part, staging, crew) *before* launching `Pre-Flight Auditor`, and pass the freshly verified `tools/inspect_craft.py` output from that frozen save so the auditor never evaluates a stale `.craft` snapshot.
- **Pass:** Finished `missions/<name>.py` path, `tools/inspect_craft.py` stage table + wet mass + LV cap, and mission goal.
- **Ask for:** Adversarial read-only audit against `AGENTS.md` Rules 1–9 and `fsw/` source:
  - Stage list order (`bottom -> top`) vs craft staging & `stop_at`.
  - Control-before-decouple & unconditional post-sep arming (`activate_engines()` outside carrier guards).
  - `require_vessel(...)` guards, `les_alt_km`, fairing altitude, LV payload cap & TWR blockers, zero-debris disposal.
  - Abort action group (crewed LES rockets): verify `tools/inspect_craft.py` reports `Abort Group (LES): OK` (LES ignition, pod decoupler, welded interstage fairing deploy, booster engine shutdown, zero non-LES engine activations).
  - Return `GO` or a numbered list of `BLOCKERS` / `RISKS` with exact line numbers.

### 5. `Draft Blueprint Author` (`self`)
- **Pass:** Target vehicle role/constraints (`sph` aircraft/SSTO or `vab` rocket), unlocked tech/part preferences, and reference draft (`docs/blueprints/daedalus_1.json` or `viper_f16.json`).
- **Ask for:**
  1. Verify every part is `UNLOCKED` via `.venv/bin/python tools/parts.py` (exact VAB/SPH titles, wet/dry mass, fuel, real KSP `CoMOffset` from `logs/studio_part_index.json`).
  2. Author `docs/blueprints/<id>.json` with clean inline stack snapping, explicit `pos3d`/`rot3d_deg`/`rot3d_deg_r`/`mirror_x` for radial/asymmetric parts, and PAW tweaks (no 2D SVG blueprint generation needed — Craft Studio V5 renders real 3D `.mu` meshes directly).
  3. Verify `0` `.mu` fallbacks via `.venv/bin/python tools/mu_parser.py --test-draft docs/blueprints/<id>.json` and empirically audit 3D clearances (all tires `Y = 0.000`, zero self-intersection/overhang, tail-strike angle, Wet->Dry CoM shift, and Kerbin Wind Tunnel stability) via `.venv/bin/python tools/studio_server.py --inspect-draft <id>`.
  4. Return created file paths, mass/TWR/CoM/static-margin summary, and verification results.
