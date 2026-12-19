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

## Standard 6-Stage Mission Pipeline (Every Mission)

| Stage | Owner & Role | Inputs | Exit Criteria |
|---|---|---|---|
| **1. Recon** | `research` — `Mission Recon` | Mission goal, active/offered contracts, target body/orbit | Verified target/SOI geometry, contract terms, unlocked parts & LV cap, `KRPC.MechJeb.json` / `fsw/` API signatures, and matching `_CANONICAL_MISSIONS` reference |
| **2. Craft Blueprint** | `self` — `Craft Blueprint Author` | Approved design constraints, Recon part/LV findings *(skip only when re-flying an unmodified existing craft)* | `docs/blueprints/<id>.json` with `0` `.mu` fallbacks and clean `tools/studio_server.py --inspect-draft <id>` audit |
| **3. Mission Author** | `self` — `Mission Author` | Approved flight profile, frozen `.craft` `inspect_craft.py` output, Recon API checks, canonical reference | `missions/<name>.py` compliant with `AGENTS.md` Rules 1–10 and `.venv/bin/python tools/lint.py` at `0` errors / `0` warnings |
| **4. Pre-Flight Auditor & Hardening** | `research` — `Pre-Flight Auditor` | Finished `missions/<name>.py` + fresh `tools/inspect_craft.py` from the frozen VAB/SPH `.craft` | Adversarial audit returns `GO` (all `BLOCKERS` resolved and re-verified `GO`) |
| **5. Operator Rollout Briefing** | Main Orchestrator | Verified `.craft` TWR/Δv, `GO` audit verdict, explicit `wait_for_player` checkpoints | Operator signs off on verified TWR/Δv, autonomy vs manual handover list, and rollout `GO` |
| **6. Post-Flight Debrief, Root-Cause Fix & Commit Gate** | Main Orchestrator (+ optional `Flight Log Investigator` / `FSW Implementer`) | Per-run logs (`logs/runs/*.log`), operator observations, workspace diff | Anomalies & calibrated constants extracted; confirmed root causes fixed in `fsw/`/`tools/`/`ksp-reference`/VAB; `missions/*.py` archived; `HANDOFF.md` updated; `tools/lint.py` `0/0`; clean `git status` committed before next mission |

## Non-Mission Delegation

| Task | Action | Subagent Type & Role |
|---|---|---|
| Flight log post-mortem (`logs/latest.log` + `fsw/*.py`) | **Delegate** | `research` — `Flight Log Investigator` |
| Post-CKAN mod/part/tech-tree audit (`tools/parts.py`, `MODS.md`) | **Delegate** | `self` — `Mod & Part Auditor` |
| Surveying `>= 3` archived missions or deep codebase research | **Delegate** | `research` — `Codebase Researcher` |
| Multi-file `fsw/`, `tools/`, or `mc/` implementation | **Delegate** | `self` — `FSW Implementer` |
| Design alignment, single `status.py`/`inspect_craft.py`, tiny (`<= 5`-line) fixes, live flight ops, `HANDOFF.md`, git | **Direct** | Main Orchestrator |

> **Enforcement:** `.agents/hooks/compaction_alert.py` monitors main-session turns for both
> single-turn context growth `>= 35k` tokens without `invoke_subagent` (`[CONTEXT SPIKE]`)
> and direct writes to `missions/*.py` or `docs/blueprints/*.json` without `invoke_subagent`
> (`[WORKFLOW NOTICE]`).

## Subagent Return Structure (Lean Without Dropping Findings)

Every subagent return message is injected verbatim into the main session's `System messages`.
Enforce structure by role without truncating real findings:
- **Ban noise, never findings:** Never paste raw diffs, full lint/build/test stdout, directory listings, or restated prompt background. Never drop a real bug, blocker, or critical metric just to look shorter.
- **Implementers / Fixers** (`Craft Blueprint Author`, `Mission Author`, `FSW Implementer`): Work lives on disk — return a compact status block only (modified file paths, key metrics, verification pass/fail, and open operator checkpoints).
- **Auditors / Investigators** (`Mission Recon`, `Pre-Flight Auditor`, `Flight Log Investigator`, `Mod & Part Auditor`, `Codebase Researcher`): Include every real blocker/finding in tight structured bullets (`file:line` -> issue -> fix) without prose padding.
- **Disk spillover for large deliverables:** If a research timeline, multi-mod part table, or forensic log analysis genuinely needs `> ~60` lines, write the full report to `scratch/<topic>.md` (or `docs/reports/`) and return an executive summary + file path.

## Brief Templates (Always Pass Ground Truth)

Every subagent starts with a clean window (`self` receives `SessionStart`'s FSW codemap automatically).
Include exact file paths, constraints, and expected return format:

### Stage 1: `Mission Recon` (`research`)
- **Pass:** Mission objective, target body/vessel/orbit, relevant active or offered contracts, and candidate LV/craft class.
- **Ask for:**
  1. Target/SOI geometry, Δv budget (capture, transfer, landing/ascent, return margins), and contract completion conditions.
  2. Unlocked part options and LV payload cap check (`ksp-reference` limits: `Hyperion 1 <= 4 t`, `Atlas 1 <= 6 t`, `Atlas 2 <= 27 t`, `Kronos 1 <= 57 t`).
  3. Exact `GameData/kRPC/*.json` (`KRPC.MechJeb.json`, `KRPC.SpaceCenter.json`) and `fsw/*.py` API verification for every planned autopilot operation or telemetry call (zero guessed names/enums).
  4. Closest canonical Gen-2 reference mission(s) in `_CANONICAL_MISSIONS` and any non-standard MechJeb ops that need explicit pre-execution Δv/UT/SOI guards.
  5. Return a tight structured recon brief (geometry/Δv table, verified APIs, risks, recommended profile).

### Stage 2: `Craft Blueprint Author` (`self`)
- **Pass:** Target vehicle role/constraints (`sph` aircraft/SSTO or `vab` rocket), Recon part/LV findings, unlocked tech/part preferences, and reference draft (`docs/blueprints/daedalus_1.json`, `viper_f16.json`, or `iris_deep_sat.json`).
- **Ask for:**
  1. Verify every part is `UNLOCKED` via `.venv/bin/python tools/parts.py` (exact VAB/SPH titles, wet/dry mass, fuel, real KSP `CoMOffset` from `logs/studio_part_index.json`).
  2. Author `docs/blueprints/<id>.json` with clean inline stack snapping, explicit `pos3d`/`rot3d_deg`/`rot3d_deg_r`/`mirror_x` for radial/asymmetric parts, and PAW tweaks (Craft Studio V5 renders real 3D `.mu` meshes directly).
  3. Verify `0` `.mu` fallbacks via `.venv/bin/python tools/mu_parser.py --test-draft docs/blueprints/<id>.json` and empirically audit 3D clearances (all tires `Y = 0.000`, zero self-intersection/overhang, tail-strike angle, Wet->Dry CoM shift, and Kerbin Wind Tunnel stability) via `.venv/bin/python tools/studio_server.py --inspect-draft <id>`.
  4. Return created file paths, mass/TWR/CoM/static-margin summary, and verification results.

### Stage 3: `Mission Author` / `FSW Implementer` (`self`)
- **Pass:**
  1. Approved mission profile, Recon findings, and operator-approved autonomy vs manual checkpoints.
  2. Exact craft staging table & Δv/TWR output from `tools/inspect_craft.py`.
  3. Canonical Gen-2 reference mission(s) to follow (`hestia_exp_4.py`, `hermes_3.py`, `cadmus_minmus.py`, `vigilance_1.py`, `ares_1.py`, `daedalus_1.py`, `orion_2.py`, or `helios_ft_1.py`) and any specific `fsw/*.py` module(s) to read in full.
  4. Hard requirement: follow `AGENTS.md` Rules 1–10 — including pre-execution Δv/UT/SOI node guards on interplanetary, solar-orbit, hyperbolic, or target-vessel MechJeb ops (never hardcode arbitrary UT wait ceilings on routine same-SOI apsis burns); `craft.set_control_from("<pod_name>")` on docked multi-craft stacks; `collect_science=False` on multi-`ScienceBox` crewed returns; `craft.abort(...)` or re-validating `while` loops (never `craft.hand_over()` fall-through) on preconditions; no back-to-back `wait_for_player` prompts — and run `.venv/bin/python tools/lint.py` until `0` errors / `0` warnings.
- **Ask for:** Created/modified file paths, step list, explicit `wait_for_player` checkpoint list, `lint.py` result, and any open operator checkpoints.

### Stage 4: `Pre-Flight Auditor` (`research`)
- **Pre-condition (VAB/SPH freeze):** Confirm the operator has finished final VAB/SPH saves (root part, staging, crew) *before* launching `Pre-Flight Auditor`, and pass the freshly verified `tools/inspect_craft.py` output from that frozen save so the auditor never evaluates a stale `.craft` snapshot.
- **Pass:** Finished `missions/<name>.py` path, frozen `.craft` `tools/inspect_craft.py` stage table + wet mass + LV cap, Recon API notes, and mission goal.
- **Ask for:** Adversarial read-only audit against `AGENTS.md` Rules 1–10 and `fsw/` source:
  - Stage list order (`bottom -> top`) vs frozen `.craft` staging & `stop_at`.
  - **Propellant-mass reconciliation:** Cross-check `inspect_craft.py` `(m_wet - m_dry)` per ascent/transfer stage against raw `--parts` tank propellant mass AND Stage 1 Recon Tsiolkovsky math (`> 5%` mismatch = automatic `NO-GO` blocker).
  - **Docked crossfeed & flow-priority check:** Whenever two fueled spacecraft dock (`Athena + Phoebe`, tankers, Gateways), verify tank flow priorities and ensure docking-port crossfeed is explicitly disabled before firing either vehicle's engine.
  - **Docked control-point safety:** Docked multi-craft scripts must use `craft.set_control_from("<pod_name>")` — never `set_control_from_root()` on docked stacks.
  - Control-before-decouple & unconditional post-sep arming (`activate_engines()` outside carrier guards).
  - `require_vessel(...)` guards, `les_alt_km`, fairing altitude, LV payload cap & TWR blockers, zero-debris disposal.
  - Abort action group (crewed LES rockets): verify `tools/inspect_craft.py` reports `Abort Group (LES): OK` (LES ignition, pod decoupler, welded interstage fairing deploy, booster engine shutdown, zero non-LES engine activations).
  - Pre-execution node guards (`node.delta_v <= budget_ms`, `0 <= (node.ut - sc.ut) <= max_wait_s`, escape/SOI checks) on **interplanetary, solar-orbit, hyperbolic, or target-vessel** MechJeb ops — and verify **no** arbitrary hardcoded UT wait-caps (`max_wait_s`) are placed on routine same-SOI apsis burns (`change_apoapsis`, `change_inclination`, `circularize`).
  - **Crewed reentry & science retention:** Multi-`ScienceBox` crewed return missions must pass `collect_science=False` to `reenter_and_land(...)`, and `sm_sep_bias_deg` must match `ksp-reference` empirical calibration (`Athena 3 = 1.0°`, `Athena 2 = 22.0°`).
  - Control-flow safety: no `craft.hand_over()` fall-through on failing preconditions (must use `craft.abort(...)` or re-validating `while` loop).
  - Handover contract: explicit list of all `wait_for_player` checkpoints, zero back-to-back prompts without substantive flight between them, and core orbital maneuvers kept automated.
  - Return `GO` or a numbered list of `BLOCKERS` / `RISKS` with exact `file:line` references. Resolve all blockers and re-verify `GO` before Stage 5.

### Stage 6: `Post-Flight Debrief, Root-Cause Fix & Commit Gate` (Main Orchestrator)
No mission closes — and no new mission begins — until all three exit gates pass:
1. **Extract flight truth:** Review per-run logs (`logs/runs/*.log`) and operator flight notes (delegate deep multi-incident forensics to `Flight Log Investigator`) to record anomalies, manual workarounds, and calibrated flight constants (`sm_sep_bias_deg`, Δv margins, chute deployment speeds, propellant/MP budgets).
2. **Close root causes on disk:** Apply confirmed fixes directly in `fsw/`, `tools/`, `.agents/skills/ksp-reference/SKILL.md`, or VAB subassemblies (delegate multi-file `fsw/`/`tools/` hardening to `FSW Implementer`), or record an explicit operator-approved VAB action item in `HANDOFF.md` — never leave flight lessons only in chat prose.
3. **Archive & clean-tree commit:** Move completed `missions/*.py` to `missions/archive/`, update `_CANONICAL_MISSIONS` in `tools/session_brief.py` if a new archetype was established, update `HANDOFF.md`, confirm `.venv/bin/python tools/lint.py` passes with `0` errors / `0` warnings and `git status` is clean, and commit.

### Non-Mission: `Flight Log Investigator` (`research`)
- **Pass:** Exact symptom/event, path `/home/schau/code/ksp/logs/latest.log` (or specific `logs/runs/*.log`), and relevant `fsw/*.py` file(s) to read in full.
- **Ask for:** Chronological timeline (timestamps + key telemetry lines), confirmed root cause, and smallest targeted fix (`<= 20` lines).

### Non-Mission: `Mod & Part Auditor` (`self`)
- **Pass:** Installed mod list, current banked science, operator tech priorities.
- **Ask for:** Run `.venv/bin/python tools/export_mods.py` (if requested) and `.venv/bin/python tools/parts.py` queries (`--unlocked`, `--next`, `--node`, part searches); return a concise markdown decision table of notable new parts, tech node costs, and any subassembly/craft implications.
