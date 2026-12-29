---
name: oops-delegation
description: >-
  Standard OOPS 6-stage subagent-first mission pipeline and specialist brief templates.
  Load before starting any mission (Recon, Craft Blueprint, Mission Author, Pre-Flight Auditor,
  Operator Rollout Briefing, Post-Flight Debrief & Commit Gate) and for flight log forensics,
  mod/part audits, archive surveys, and multi-file FSW/tools work.
---

# OOPS Mission Pipeline & Specialist Subagent Playbook

The main conversation is the **Flight Director / Orchestrator**: it aligns with the operator on
mission goals and architecture, runs quick live checks (`tools/status.py`, `tools/inspect_craft.py`),
applies tiny (`<= 5`-line) fixes, updates `HANDOFF.md`, and handles git.

Every mission follows the **6-Stage Mission Pipeline** below, and specialist research/implementation
runs in isolated `research` or `self` subagents so raw logs, part tables, and file scans evaporate
when the subagent exits.

> **Fast-Path (Repeat LKO Sorties):** Repeat LKO resupply or crew-rotation flights on an
> already-qualified craft skip Stage 2 (`Craft Blueprint`) and keep Stage 1 (`Recon`) minimal
> (contract/target orbit/Snacks check only).

## Standard 6-Stage Mission Pipeline (Every Mission)

| Stage | Owner & Role | Inputs | Exit Criteria |
|---|---|---|---|
| **1. Recon** | `research` — `Mission Recon` | Mission goal, active/offered contracts, target body/orbit, last `1–2` reports in `missions/*/report.md` or `missions/archive/reports/` for same craft/LV | Verified target/SOI geometry, contract terms, unlocked parts & LV cap ([docs/reference/fleet.md](file:///home/schau/code/ksp/docs/reference/fleet.md)), prior craft/LV lessons from debrief reports, `KRPC.MechJeb.json` / `fsw/` API signatures, and matching `_CANONICAL_MISSIONS` reference |
| **2. Craft Blueprint *(opt-in)*** | `self` — `Craft Blueprint Author` | Approved design constraints, Recon part/LV findings *(always ask operator yes/no first; skip when declined or re-flying an unmodified craft)* | `docs/blueprints/<id>.json` with `0` `.mu` fallbacks and clean `tools/studio_server.py --inspect-draft <id>` audit |
| **3. Mission Author** | `self` — `Mission Author` | Approved flight profile, frozen `.craft` `inspect_craft.py` output, Recon API checks, canonical reference | Thin linear `missions/<slug>/<script>.py` (or flat `missions/<name>.py`, `~100–250` LOC), **read-only on `fsw/`**, declaring `CONTRACT = MissionContract(...)` over `fsw/specs.py` + `fsw/phases.py`, plain-English `mission.step(...)` names, compliant with `AGENTS.md` Rules 1–9 and `.venv/bin/python tools/lint.py` at `0` errors / `0` warnings |
| **4. Pre-Flight Auditor & Hardening** | `research` — `Pre-Flight Auditor` | Finished mission script(s), fresh `tools/inspect_craft.py` from frozen VAB/SPH `.craft`, last `1–2` reports in `missions/*/report.md` or `missions/archive/reports/` for same craft/LV | Adversarial hardware/staging/Δv/API/simplicity audit + prior-report follow-up check returns `GO` (all `BLOCKERS` resolved and re-verified `GO`) |
| **5. Operator Rollout Briefing** | Main Orchestrator | Verified `.craft` TWR/Δv, `GO` audit verdict, explicit `wait_for_player` checkpoints | Operator signs off on verified TWR/Δv, autonomy vs manual handover list, and rollout `GO` |
| **6. Post-Flight Debrief, Report, Root-Cause Fix & Commit Gate** | Main Orchestrator + `self` — `Flight Debrief Analyst` (+ optional `Flight Log Investigator` / `FSW Implementer`) | Mission logs (`missions/<slug>/logs/*.log`), flight telemetry (`missions/<slug>/logs/*.jsonl`), operator/orchestrator notes, workspace diff | Structured `<= 60`-line report written to `missions/<slug>/report.md` (archive sentinel for folder missions); confirmed root causes fixed in `fsw/`/`tools/`/`ksp-reference`/VAB; `HANDOFF.md` updated; `tools/lint.py` `0/0`; clean `git status` committed before next mission |

## Non-Mission Delegation

| Task | Action | Subagent Type & Role |
|---|---|---|
| Flight log post-mortem (`logs/latest.log` + `fsw/*.py`) | **Delegate** | `research` — `Flight Log Investigator` |
| Photo / screenshot visual inspection (`.png`/`.webp`/`.jpg`) | **Delegate** | `research` — `Photo Analyst` ([photo-analyst](file:///home/schau/code/ksp/.agents/skills/photo-analyst/SKILL.md)) |
| Post-CKAN mod/part/tech-tree audit (`tools/parts.py`, `MODS.md`) | **Delegate** | `self` — `Mod & Part Auditor` |
| Surveying `>= 3` archived missions or deep codebase research | **Delegate** | `research` — `Codebase Researcher` |
| Multi-file `fsw/`, `tools/`, or `mc/` implementation | **Delegate** | `self` — `FSW Implementer` |
| Design alignment, single `status.py`/`inspect_craft.py`, tiny (`<= 5`-line) fixes, live flight ops, `HANDOFF.md`, git | **Direct** | Main Orchestrator |

> **Enforcement:** `.agents/hooks/compaction_alert.py` monitors main-session turns for both
> single-turn context growth `>= 35k` tokens without `invoke_subagent` (`[CONTEXT SPIKE]`)
> and direct writes to active `missions/*.py` / `missions/<slug>/*.py` or `docs/blueprints/*.json`
> without `invoke_subagent` (`[WORKFLOW NOTICE]`).

## Standardized Mission Filesystem Layout (`tools/missions.py`)

Each mission is self-contained under `missions/<slug>/` (`<script>.py`, `report.md`, gitignored `logs/` for run `.log` + flight `.jsonl`, and gitignored `screenshots/` for WebP captures). `logs/` holds only the `logs/latest.log` symlink, `logs/claude/`, and tool JSON caches; non-mission ad-hoc `/api/photo` shots land in `scratch/photos/`.

- **Per-mission folder (standard for all new missions):** `missions/<slug>/<script>.py` (single or multi-craft scripts under one folder).
  - **Active** while `missions/<slug>/report.md` does not exist — linted by `tools/lint.py`, listed as active in `tools/session_brief.py`, and shown under **Active** in Mission Control V5.
  - **Archived automatically** once Stage 6 writes `missions/<slug>/report.md` (the archive sentinel) — zero file moves needed; skipped by `tools/lint.py`, excluded from active `session_brief.py`, and shown under **Archived** in Mission Control V5 with one-click report viewing and launch.
- **Legacy archive:** `missions/archive/<name>.py` (with historical `logs/`, `screenshots/`, and `reports/<name>.md`) — always archived and directly re-launchable from Mission Control V5's **Archived** tab.

## Subagent Return Structure (Lean Without Dropping Findings)

Every subagent return message is injected verbatim into the main session's `System messages`:
- **Ban noise, never findings:** Never paste raw diffs, full lint/build/test stdout, directory listings, or restated prompt background. Never drop a real bug, blocker, or critical metric.
- **Implementers / Fixers** (`Craft Blueprint Author`, `Mission Author`, `FSW Implementer`): Work lives on disk — return a compact status block only (modified file paths, key metrics, verification pass/fail, and open operator checkpoints).
- **Auditors / Investigators** (`Mission Recon`, `Pre-Flight Auditor`, `Flight Log Investigator`, `Mod & Part Auditor`, `Codebase Researcher`): Cap return messages at **`<= 35` lines** — include every real blocker/finding in tight structured bullets (`file:line` -> issue -> fix) without prose padding, and never duplicate replies before and after `update_steps`.
- **Disk spillover:** If a report genuinely needs `> 35` lines (e.g., detailed tables or full audits), write it to `scratch/<topic>.md` and return a `<= 35`-line executive summary + file path.

## Brief Templates (Always Pass Ground Truth)

Every subagent starts with a clean window (`self` receives `SessionStart`'s FSW codemap automatically). Keep `invoke_subagent` / `send_message` briefs lean (`<= ~350` words) — point to file paths instead of pasting full staging tables or spec blocks. **Subagent model / effort cap (operator-requested):** Never let subagents inherit `XHigh` from the main session — explicitly set `Model` to **`High`** (e.g. `Gemini Neon (High)`) for `Mission Recon`, `Mission Author`, `Pre-Flight Auditor`, `Flight Debrief Analyst`, `Photo Analyst`, `Mod & Part Auditor`, and `Codebase Researcher`, and cap heavy `Craft Blueprint Author`, `FSW Implementer`, and `Flight Log Investigator` runs at **`High`** (e.g. `Gemini Neon (High)`) unless the operator explicitly requests `XHigh`. In main, never `read_file` injected `AGENTS.md`, full `fsw/*.py`, large `.cfg` files, or full `git diff` (use `git diff --stat`), omit `--parts` on routine `inspect_craft.py` checks (reserve `--parts` for Stage 2/4 subagents), and start a fresh session before Stage 1 of a major mission after a tooling/FSW sprint.

### Stage 1: `Mission Recon` (`research`)
- **Interplanetary pre-check (Main Orchestrator, before Stage 3):** For any interplanetary mission, ask the operator to load an idle LKO vessel (e.g., `Hestia 1` or `Hestia 2`) and run `.venv/bin/python tools/status.py --window <Body>` to lock MechJeb's exact departure `Y/D`, `+days`, and `Δv` (and confirm `Hestia 1`'s Snacks runway covers the wait) before authorizing Stage 3 Mission Author.
- **Pass:** Mission objective, target body/vessel/orbit, relevant active or offered contracts, live `--window <Body>` output (if interplanetary), and candidate LV/craft class.
- **Ask for:**
  1. Target/SOI geometry, Δv budget (capture, transfer, landing/ascent, return margins), and contract completion conditions.
  2. Unlocked part options and LV payload cap check against [docs/reference/fleet.md](file:///home/schau/code/ksp/docs/reference/fleet.md) and `fsw/specs.py`.
  3. Check the last `1–2` post-flight reports (`tools.missions.list_mission_reports()`: `missions/*/report.md` and `missions/archive/reports/*.md`) for the same craft/LV (if present) and carry forward any calibrated constants, anomalies, or open follow-ups.
  4. Exact `GameData/kRPC/*.json` (`KRPC.MechJeb.json`, `KRPC.SpaceCenter.json`) and `fsw/` API verification for every planned autopilot operation or telemetry call (zero guessed names/enums).
  5. Closest canonical Gen-2 reference mission(s) in `_CANONICAL_MISSIONS` and any non-standard MechJeb ops that need explicit pre-execution Δv/UT/SOI guards (implemented in `fsw/`, never duplicated inline).
  6. **Payload-part reconciliation:** Enumerate every science instrument and SCANsat scanner physically mounted on the target craft (`inspect_craft.py --parts`), verify each experiment's `biomeMask`/`situationMask` and save status, and explicitly state which ones the mission script must run (`phases.do_science`, `sweep_orbital_science`, `craft.start_scansat`) vs which are already complete or out of zone.
  7. Return a tight structured recon brief (geometry/Δv table, payload reconciliation, prior-report findings, verified APIs, risks, recommended profile).

### Stage 2: `Craft Blueprint Author` (`self`) — Ask Operator Yes/No First
- **Opt-in gate:** Before launching `Craft Blueprint Author`, always ask the operator in plain text whether they want a Craft Studio blueprint (`docs/blueprints/<id>.json`). Most builds do not need one — if no, give a concise VAB/SPH parts/settings checklist and skip straight to VAB save + Stage 3.
- **Pass:** Target vehicle role/constraints (`sph` aircraft/SSTO or `vab` rocket), Recon part/LV findings, unlocked tech/part preferences, and reference draft (`docs/blueprints/daedalus_1.json`, `docs/blueprints/helios_2.json`, or `docs/blueprints/iris_deep_tdrs.json`).
- **Ask for:**
  1. Verify every part is `UNLOCKED` via `.venv/bin/python tools/parts.py` (exact VAB/SPH titles, wet/dry mass, fuel, real KSP `CoMOffset` from `logs/studio_part_index.json`).
  2. Author `docs/blueprints/<id>.json` with clean inline stack snapping, explicit `pos3d`/`rot3d_deg`/`rot3d_deg_r`/`mirror_x` for radial/asymmetric parts, and PAW tweaks.
  3. Verify `0` `.mu` fallbacks via `.venv/bin/python tools/mu_parser.py --test-draft docs/blueprints/<id>.json` and audit 3D clearances (`Y = 0.000` tires, zero overlap, tail-strike, Wet->Dry CoM shift, Kerbin Wind Tunnel) via `.venv/bin/python tools/studio_server.py --inspect-draft <id>`.
  4. Return created file paths, mass/TWR/CoM/static-margin summary, and verification results.

### Stage 3: `Mission Author` (`self`) — Read-Only on `fsw/`
- **Pass:**
  1. Approved mission profile, Recon findings, and operator-approved autonomy vs manual checkpoints.
  2. Frozen `.craft` name/path (have the subagent run `tools/inspect_craft.py "<name>" --parts` directly rather than pasting full dumps) or a compact stage/Δv summary.
  3. Canonical Gen-2 reference mission(s) to follow (`athena_3_ft1.py`, `helios_2_ft2b.py`, `hestia_exp_4.py`, `hermes_3.py`, `cadmus_minmus.py`, `vigilance_1.py`, `daedalus_1.py`) and any specific `fsw/*.py` module(s) to read in full.
  4. **Hard thin-mission, contract & phase constraints (`AGENTS.md` Rules 1–9):**
     - **Read-only on `fsw/`:** Stage 3 `Mission Author` is strictly **read-only on `fsw/`** — compose existing `fsw/phases.py` + `Craft` calls and use `phases.handover()` for 10-second manual tasks (such as SCANsat warping). If a genuine `fsw/` gap exists, stop and flag it for operator approval instead of inventing new `fsw/` wrappers mid-Stage 3.
     - **Contract + Phase-First architecture:** Declare `CONTRACT = MissionContract(craft=..., stages=(...), crew=(...))` from `fsw/specs.py` (passed into `Mission(..., contract=CONTRACT)`) and compose flight phases via `fsw/phases.py` (`liftoff`, `separate`, `flyby`, `capture`, `land`, `rendezvous`, `deorbit`, `reenter`, `handover`, `do_science`) — **zero** hardcoded fleet part literals or raw reentry parameter overrides (`pe_km`, `target_lon`, `sm_sep_bias_deg`, `descent_angles`), both statically enforced by `tools/lint.py`.
     - **Plain-English `mission.step(...)` names:** Write readable step names (`"kerbin_launch"`, `"mun_transfer"`, `"capsule_reentry"`, `"surface_liftoff"`) — **zero** NASA/aviation acronym step names (`tmi`, `tli`, `tei`, `loi`, `tand`, `fith`, `lor`, `iaf`, `agl`, `vrot`, `vapp`, `vtd`, `mtow`, `sm`, `cm`, `csm`, `les`, `ssto`, `lko`, `s1`, `s2`), statically enforced by `tools/lint.py`.
     - **Thin linear scripts & zero redundant guard boilerplate:** Target **`~100–250` LOC** calling `phases.<op>(...)` / `craft.require(craft.<op>())` — **zero** raw `ctx.mj.*`, `add_node()`, `throttle =`, `control.forward =`, copy-pasted inline `_guarded_node_burn` wrappers, custom `_guard_*` / top-level private `def _...(` mission helpers (warned by `tools/lint.py`; `# lint: ignore private-helper` only for a genuine pure callback), or redundant child-script `require_vessel(...)` boilerplate (`verify_contract` + `arm_stage` is enough). Only add guards that actually change mission behavior (e.g., breaking out of a multi-hop loop early); omit dead non-happy-path checks that add failure surface without helping.
     - **Burn sanity caps (`max_dv_ms`):** Use generous **`2–3x` nominal** sanity caps on complex interplanetary, Lambert, or plane-change burns, and omit tight hair-trigger `max_dv_ms` caps (and arbitrary `max_wait_s` UT caps) on routine same-SOI apsis burns.
     - **Leave 10-second chores to the operator:** LKO/S2 disposals (or `<= 30`-line `course_correction` at most), SCANsat warping, reentry science shuffling, simple post-standoff docks when faster manually, crew transfers, and speculative recovery trees.
     - **`wait_for_player()` / `hand_over()` prompts:** `<= 2` short lines (`<= 200` chars), action + when to press Continue only — zero keybinds (`'['` / `']'`), part IDs, or mission recaps. No back-to-back prompts.
     - **Specific craft safety details:** `fsw/phases.py` automatically handles control-before-decouple, docking crossfeed lock, parent-scoped engine activation/deployment, decoupled science via `phases.do_science(...)` (`copies=2` on `2× ScienceBox` crafts), and calibrated SM-separation bias interpolation; for bespoke non-fleet payloads, preserve `craft.set_control_from("<pod_name>")`, keep `activate_engines()` outside carrier guards, and use `craft.abort(...)` or re-validating `while` loops (never `craft.hand_over()` fall-through) on preconditions; 1-line module docstring.
     - Run `.venv/bin/python tools/lint.py` until `0` errors / `0` warnings (this also statically validates `MissionContract` against the saved `.craft` file).
- **Ask for:** Created/modified file paths, LOC count, step list, explicit `wait_for_player` checkpoint list, `lint.py` result, and any open operator checkpoints.

### Stage 4: `Pre-Flight Auditor` (`research`)
- **Pre-condition (VAB/SPH freeze):** Confirm the operator has finished final VAB/SPH saves (root part, staging, crew) *before* launching `Pre-Flight Auditor`, and pass the freshly verified `tools/inspect_craft.py` output from that frozen save.
- **Pass:** Finished `missions/<slug>/<script>.py` (or `missions/<name>.py`) path, frozen `.craft` name (auditor runs `tools/inspect_craft.py "<name>" --parts`) + LV cap, Recon notes/path, and mission goal.
- **Ask for:** Adversarial read-only audit focused strictly on **hardware/staging/Δv/API truth AND thin-mission discipline** (never push authors to bolt on speculative or untested defensive code):
  - **Prior flight reports:** Read the last `1–2` reports in `missions/*/report.md` or `missions/archive/reports/` for the same craft/LV (if present) and confirm every prior follow-up, calibrated constant, and failure mode is addressed.
  - **Simplicity & boundary `NO-GO` blockers:** Flag any **unapproved `fsw/` additions**, **private `def _*(` mission helpers** (including custom `_guard_*` helpers unless explicitly justified as a pure callback), **speculative recovery trees**, **raw MechJeb bypasses** (`ctx.mj.*`, `add_node()`, manual throttle/attitude loops, copy-pasted `_guarded_node_burn`), **`> 300`-LOC script bloat**, **automating 10-second human chores**, **acronym `mission.step(...)` names**, or **`> 2`-line (`> 200`-char) handover prompts** as `NO-GO` blockers.
  - **Contract, stage & propellant ground truth:** Verify `MissionContract` matches the frozen `.craft` (and `tools/lint.py` passes `0/0`); verify stage list order (`bottom -> top`) vs frozen `.craft` & `stop_at`; cross-check `inspect_craft.py` `(m_wet - m_dry)` per ascent/transfer stage against raw `--parts` tank propellant mass AND Stage 1 Recon Tsiolkovsky math (`> 5%` mismatch = `NO-GO` blocker).
  - **Docked stack & separation safety:** Verify docking-port crossfeed is disabled on fueled docked stacks, `craft.set_control_from("<pod_name>")` is used (never `set_control_from_root()` on docked stacks), control-before-decouple is respected, and child `activate_engines()` sits outside carrier guards (never risking Stage 0 / `Top TD-06` / chute trips).
  - **Craft & launch gates:** `verify_contract` + `arm_stage` coverage (do **not** require redundant `require_vessel(...)` boilerplate on standard phase-first/child scripts), `les_alt_km`, fairing altitude, LV payload cap ([docs/reference/fleet.md](file:///home/schau/code/ksp/docs/reference/fleet.md)), TWR blockers, CryoTanks eclipse EC endurance warnings, zero-debris disposal, and crewed LES `Abort Group (LES): OK`.
  - **Payload-part reconciliation (`NO-GO` blocker):** Cross-check every science instrument and SCANsat scanner in `inspect_craft.py --parts` against the mission script — any untouched mounted science instrument or SCANsat scanner silently omitted from `phases.do_science` / `sweep_orbital_science` / `craft.start_scansat` is a `NO-GO` blocker.
  - **API, node-guard & reentry truth:** Verify every kRPC/MechJeb/FSW signature against ground truth; verify `fsw/` pre-execution node guards on interplanetary/solar/hyperbolic/target-vessel ops, flag **tight hair-trigger `max_dv_ms` caps** on routine apsis burns (expect generous `2–3x` nominal caps on complex interplanetary/Lambert/plane-change burns and **no** arbitrary `max_wait_s` UT caps on routine same-SOI apsis burns); verify `copies=2` dual-stack science (`2× ScienceBox`) on lab-bound crewed returns and calibrated `sm_sep_bias_deg` via `fsw/specs.py`; verify no `craft.hand_over()` fall-through on failing preconditions.
  - **Handover contract:** Explicit list of all `wait_for_player` checkpoints, zero back-to-back prompts, and core orbital maneuvers automated.
  - Return `GO` or a numbered list of `BLOCKERS` / `RISKS` (`<= 35` lines; spill detailed tables to `scratch/<topic>.md`) with exact `file:line` references. Resolve all blockers and re-verify `GO` before Stage 5.

### Stage 6: `Post-Flight Debrief, Report, Root-Cause Fix & Commit Gate` (Main Orchestrator + `Flight Debrief Analyst`)
No mission closes — and no new mission begins — until all four exit gates pass:
1. **Generate structured post-flight report (`self` — `Flight Debrief Analyst`):** Delegate to a `Flight Debrief Analyst` (`self`) subagent passing the mission slug, mission log path(s) (`missions/<slug>/logs/*.log`), flight telemetry path(s) (`missions/<slug>/logs/*.jsonl`), and operator/orchestrator flight notes. It writes a strictly capped **`<= 60`-line** report to `missions/<slug>/report.md` (which automatically archives the folder via the `report.md` sentinel) with four sections:
   - **Outcome & Cost:** plain result, hull/crew status, funds/Δv/time cost (zero spin).
   - **Planned vs Actual Δv:** compact phase/stage budget comparison table.
   - **Anomalies & Workarounds:** chronological list with timestamps/UT and root cause (delegate deep multi-incident code forensics to `Flight Log Investigator` when needed).
   - **Calibrated Constants & Follow-ups:** measured `sm_sep_bias_deg`, chute speeds, propellant/MP margins, and concrete FSW/VAB action items.
   - **FSW, Mission & Pipeline Refinements:** proactively flag awkward script seams worth promoting into `fsw/phases.py` or `fsw/specs.py`, over-cautious/non-happy-path guards that added failure surface without helping, and targeted tweaks to `Mission Author` / `Pre-Flight Auditor` / `lint.py` rules. **`None` is an explicitly valid and encouraged outcome when a flight ran cleanly — never invent nitpicks or busywork.**
2. **Close root causes on disk (Standard Post-Flight Debrief & Fix Loop):** Never leave flight lessons only in chat prose. When a flight surfaces anomalies or refinements, execute this deterministic loop:
   - **(a) List all issues:** Enumerate every distinct flight anomaly, FSW seam, lint gap, or VAB item up front.
   - **(b) Parallel root-cause investigation:** Launch parallel `research` (`Flight Log Investigator`) subagents — one per issue at **`High`** reasoning — to confirm root causes from logs, telemetry, and `fsw/` source.
   - **(c) Resolve one topic at a time:** Walk through issues with the operator strictly one topic at a time; hold other investigators' findings until the current topic is resolved.
   - **(d) Isolated implement -> audit -> integrate cycle:** For each approved code, lint, or FSW fix, run an isolated-worktree `self` Implementer (`Workspace: "share"` — creates an isolated git worktree sharing repo storage, not `inherit`; **`High`** reasoning) -> independent `research` Auditor (**`High`** reasoning) -> integrate and commit to `main` (or record explicit operator-approved VAB action items in `HANDOFF.md`).
   - **Mandatory Anti-Bandaid Auditor Gate:** The independent Auditor must **reject** any post-flight bug fix unless it satisfies both criteria:
     1. **Lowest shared FSW default:** The fix lives at the lowest shared `fsw/` default (never a mission-only kwarg workaround unless strictly hardware-specific).
     2. **Executable regression guard:** The change includes a regression test (`tests/`) or `tools/lint.py` rule that fails without the fix.
3. **Archive & clean-tree commit:** For per-mission folders, writing `missions/<slug>/report.md` archives the folder in place (no file move required); for legacy flat `missions/<name>.py` scripts, move to `missions/archive/`. Update `_CANONICAL_MISSIONS` in `tools/session_brief.py` if a new archetype was established, update `HANDOFF.md`, confirm `.venv/bin/python tools/lint.py` passes with `0` errors / `0` warnings and `git status` is clean, and commit.
4. **Verify report cap:** Confirm `missions/<slug>/report.md` is `<= 60` lines so future Stage 1 Recon and Stage 4 Auditor runs stay lean.

### Non-Mission: `Flight Log Investigator` (`research`)
- **Pass:** Exact symptom/event, path `/home/schau/code/ksp/logs/latest.log` (or specific `missions/<slug>/logs/*.log`), and relevant `fsw/*.py` file(s) to read in full.
- **Ask for:** Chronological timeline (timestamps + key telemetry lines), confirmed root cause, and smallest targeted fix (`<= 20` lines).

### Non-Mission: `Mod & Part Auditor` (`self`)
- **Pass:** Installed mod list, current banked science, operator tech priorities.
- **Ask for:** Run `.venv/bin/python tools/export_mods.py` (if requested) and `.venv/bin/python tools/parts.py` queries (`--unlocked`, `--next`, `--node`, part searches); return a concise markdown decision table of notable new parts, tech node costs, and any subassembly/craft implications.
