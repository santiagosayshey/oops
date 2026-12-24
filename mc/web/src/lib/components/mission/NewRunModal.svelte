<script lang="ts">
  import { mcStore } from "$lib/stores/mc.svelte";
  import type { MissionScriptInfo, RunInfo } from "$lib/types/mc";
  import { runDisplayName } from "$lib/utils";
  import { Button, Badge } from "$lib/components/ui";
  import { AlertTriangle, FileText, Loader2, Play, RefreshCw, Search, Terminal, X } from "lucide-svelte";

  type MissionScope = "active" | "archived";

  interface Props {
    open: boolean;
    initialScript?: string | null;
    initialFromStep?: string | null;
    initialShowReport?: boolean;
    onclose: () => void;
    onstarted?: (run: RunInfo) => void;
  }

  let {
    open,
    initialScript = null,
    initialFromStep = null,
    initialShowReport = false,
    onclose,
    onstarted,
  }: Props = $props();

  let missionScope = $state<MissionScope>("active");
  let missionFilter = $state<string>("");
  let selectedScript = $state<string>("");
  let fromStep = $state<string>("");
  let noWarp = $state<boolean>(false);
  let verbose = $state<boolean>(false);
  let dryRun = $state<boolean>(false);
  let confirmConcurrent = $state<boolean>(false);
  let requireConcurrentOverride = $state<boolean>(false);
  let submitting = $state<boolean>(false);
  let errorMsg = $state<string | null>(null);

  // Inline report viewer state
  let reportOpen = $state<boolean>(false);
  let reportLoading = $state<boolean>(false);
  let reportContent = $state<string | null>(null);
  let reportError = $state<string | null>(null);
  let loadedReportPath = $state<string | null>(null);

  const activeMissions = $derived(mcStore.activeMissions);
  const archivedMissions = $derived(mcStore.archivedMissions);
  const scopeMissions = $derived(
    missionScope === "active" ? activeMissions : archivedMissions,
  );
  const showFilterInput = $derived(
    missionScope === "archived" || scopeMissions.length > 10,
  );

  function filterList(list: MissionScriptInfo[], query: string): MissionScriptInfo[] {
    const q = query.trim().toLowerCase();
    if (!q) return list;
    return list.filter(
      (m) =>
        m.name.toLowerCase().includes(q) ||
        m.path.toLowerCase().includes(q) ||
        (m.group ?? "").toLowerCase().includes(q) ||
        m.docstring.toLowerCase().includes(q),
    );
  }

  const filteredMissions = $derived(filterList(scopeMissions, missionFilter));

  const currentMission = $derived<MissionScriptInfo | null>(
    mcStore.missions.find((m) => m.path === selectedScript || m.name === selectedScript) ?? null,
  );

  const showConcurrencyGuard = $derived(mcStore.hasRunningMission || requireConcurrentOverride);
  const runningNames = $derived(mcStore.runningMissions.map((r) => runDisplayName(r)).join(", "));

  const cliPreview = $derived.by(() => {
    const scriptPath = currentMission?.path || (selectedScript ? selectedScript : "missions/<script>.py");
    const parts = [".venv/bin/python", scriptPath];
    if (fromStep) parts.push("--from", fromStep);
    if (noWarp) parts.push("--no-warp");
    if (verbose) parts.push("-v");
    if (dryRun) parts.push("--dry-run");
    return parts.join(" ");
  });

  const canLaunch = $derived(
    !submitting &&
      Boolean(selectedScript) &&
      (!showConcurrencyGuard || confirmConcurrent),
  );

  function resetReportState() {
    reportOpen = false;
    reportLoading = false;
    reportContent = null;
    reportError = null;
    loadedReportPath = null;
  }

  async function loadReport(reportPath: string) {
    reportOpen = true;
    if (loadedReportPath === reportPath && reportContent !== null) {
      reportError = null;
      return;
    }
    reportLoading = true;
    reportError = null;
    reportContent = null;
    const result = await mcStore.fetchMissionReport(reportPath);
    // Ignore stale response if user switched missions while loading
    if (currentMission?.report_path !== reportPath) {
      return;
    }
    reportLoading = false;
    if (!result.ok) {
      reportError = result.detail;
      loadedReportPath = null;
      return;
    }
    reportContent = result.content;
    loadedReportPath = result.path;
  }

  function handleToggleReport() {
    const reportPath = currentMission?.report_path;
    if (!reportPath) return;
    if (reportOpen) {
      reportOpen = false;
      return;
    }
    void loadReport(reportPath);
  }

  // Sync initial selection strictly on modal open transition
  let wasOpen = false;
  $effect(() => {
    if (open && !wasOpen) {
      wasOpen = true;
      errorMsg = null;
      confirmConcurrent = false;
      requireConcurrentOverride = false;
      noWarp = false;
      verbose = false;
      dryRun = false;
      missionFilter = "";
      resetReportState();

      if (mcStore.missions.length === 0) {
        void mcStore.refreshMissions();
      }

      if (initialScript) {
        const match = mcStore.missions.find(
          (m) => m.path === initialScript || m.name === initialScript,
        );
        if (match) {
          missionScope = match.archived ? "archived" : "active";
          selectedScript = match.path;
          if (initialShowReport && match.report_path) {
            void loadReport(match.report_path);
          }
        } else {
          missionScope = "active";
          selectedScript = initialScript;
        }
      } else {
        missionScope = "active";
        selectedScript = mcStore.activeMissions[0]?.path ?? "";
      }

      fromStep = initialFromStep ?? "";
    } else if (!open && wasOpen) {
      wasOpen = false;
    }
  });

  // Auto-select first script in current scope if missions finish loading while modal is open
  $effect(() => {
    if (open && !selectedScript && !missionFilter.trim() && scopeMissions.length > 0) {
      selectedScript = scopeMissions[0].path;
    }
  });

  function handleScopeChange(nextScope: MissionScope) {
    if (missionScope === nextScope) return;
    missionScope = nextScope;
    missionFilter = "";
    resetReportState();
    const nextList = nextScope === "active" ? activeMissions : archivedMissions;
    selectedScript = nextList[0]?.path ?? "";
    fromStep = "";
    errorMsg = null;
  }

  function handleFilterInput(nextQuery: string) {
    missionFilter = nextQuery;
    const nextFiltered = filterList(scopeMissions, nextQuery);
    if (!nextFiltered.some((m) => m.path === selectedScript)) {
      selectedScript = nextFiltered[0]?.path ?? "";
      resetReportState();
      const nextMission = nextFiltered[0] ?? null;
      if (fromStep && (!nextMission || !nextMission.steps.includes(fromStep))) {
        fromStep = "";
      }
    }
  }

  function handleScriptChange(nextPath: string) {
    selectedScript = nextPath;
    resetReportState();
    const nextMission = mcStore.missions.find(
      (m) => m.path === nextPath || m.name === nextPath,
    );
    if (fromStep && (!nextMission || !nextMission.steps.includes(fromStep))) {
      fromStep = "";
    }
    errorMsg = null;
  }

  async function handleSubmit(e: SubmitEvent) {
    e.preventDefault();
    if (!canLaunch) return;

    submitting = true;
    errorMsg = null;

    const result = await mcStore.startRun({
      script: currentMission?.path ?? selectedScript,
      from_step: fromStep || null,
      no_warp: noWarp,
      verbose,
      dry_run: dryRun,
      force_concurrent: showConcurrencyGuard ? confirmConcurrent : false,
    });

    submitting = false;

    if (!result.ok) {
      errorMsg = result.detail;
      if (result.status === 409) {
        requireConcurrentOverride = true;
      }
      return;
    }

    if (result.run && onstarted) {
      onstarted(result.run);
    }
    onclose();
  }

  function handleWindowKeydown(e: KeyboardEvent) {
    if (!open) return;
    if (e.key === "Escape" && !submitting) {
      e.preventDefault();
      onclose();
    }
  }
</script>

<svelte:window onkeydown={handleWindowKeydown} />

{#if open}
  <!-- svelte-ignore a11y_click_events_have_key_events -->
  <!-- svelte-ignore a11y_no_static_element_interactions -->
  <div
    class="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-[2px] p-4"
    onclick={(e) => {
      if (e.target === e.currentTarget && !submitting) onclose();
    }}
  >
    <div
      class="w-full max-w-[560px] rounded-md border border-border bg-popover text-popover-foreground shadow-2xl overflow-hidden"
      role="dialog"
      aria-modal="true"
      aria-labelledby="new-run-modal-title"
    >
      <div class="flex items-start justify-between gap-4 px-5 py-4 border-b border-border">
        <div>
          <h2 id="new-run-modal-title" class="text-[15.5px] font-semibold tracking-tight text-foreground">
            Start Mission Run
          </h2>
          <p class="mt-0.5 text-[12.5px] text-muted-foreground">
            Spawns an isolated run tab with its own per-run log stream.
          </p>
        </div>
        <button
          type="button"
          class="inline-flex items-center justify-center h-7 w-7 rounded-sm text-muted-foreground hover:text-foreground hover:bg-secondary transition-colors cursor-pointer"
          onclick={() => !submitting && onclose()}
          aria-label="Close modal"
        >
          <X class="h-4 w-4" />
        </button>
      </div>

      <form onsubmit={handleSubmit}>
        <div class="px-5 py-4 flex flex-col gap-4 max-h-[76vh] overflow-y-auto">
          {#if showConcurrencyGuard}
            <div
              class="rounded-md border border-[color:var(--status-warn-border)] bg-[color:var(--status-warn-bg)] p-3.5 text-[12.5px] text-amber-100"
              role="alert"
            >
              <div class="flex items-start gap-2.5">
                <AlertTriangle class="h-4 w-4 text-[var(--status-warn)] shrink-0 mt-0.5" />
                <div class="min-w-0 flex-1">
                  <div class="font-semibold text-amber-200">
                    Active-Vessel Concurrency Guard
                  </div>
                  <p class="mt-1 text-amber-100/90 leading-relaxed">
                    {#if runningNames}
                      <span class="tabular-mono font-medium text-amber-50">{runningNames}</span>
                      is currently <span class="font-semibold">RUNNING</span> on KSP's active vessel.
                    {:else}
                      Another mission script is currently <span class="font-semibold">RUNNING</span> on KSP's active vessel.
                    {/if}
                    Wait for handover/completion or confirm you are intentionally switching vessels.
                  </p>
                  <label class="mt-2.5 flex items-center gap-2 cursor-pointer select-none text-[12.5px] text-amber-50 font-medium">
                    <input
                      type="checkbox"
                      bind:checked={confirmConcurrent}
                      class="h-3.5 w-3.5 rounded-xs accent-amber-400 cursor-pointer"
                    />
                    <span>I confirm I want to run concurrently with an active mission</span>
                  </label>
                </div>
              </div>
            </div>
          {/if}

          <div>
            <div class="flex items-center justify-between gap-2 mb-2">
              <div class="flex items-center gap-2.5">
                <label for="new-run-script" class="text-[12px] font-medium text-foreground">
                  Mission Script
                </label>
                <div
                  class="inline-flex items-center rounded-sm border border-border bg-background p-0.5"
                  role="group"
                  aria-label="Mission scope"
                >
                  <button
                    type="button"
                    onclick={() => handleScopeChange("active")}
                    aria-pressed={missionScope === "active"}
                    class="h-6 px-2 rounded-xs text-[11px] font-medium tabular-mono whitespace-nowrap transition-colors cursor-pointer {missionScope === 'active'
                      ? 'bg-secondary text-foreground'
                      : 'text-muted-foreground hover:text-foreground'}"
                  >
                    Active ({activeMissions.length})
                  </button>
                  <button
                    type="button"
                    onclick={() => handleScopeChange("archived")}
                    aria-pressed={missionScope === "archived"}
                    class="h-6 px-2 rounded-xs text-[11px] font-medium tabular-mono whitespace-nowrap transition-colors cursor-pointer {missionScope === 'archived'
                      ? 'bg-secondary text-foreground'
                      : 'text-muted-foreground hover:text-foreground'}"
                  >
                    Archived ({archivedMissions.length})
                  </button>
                </div>
              </div>
              <button
                type="button"
                class="inline-flex items-center gap-1 text-[11.5px] text-muted-foreground hover:text-foreground cursor-pointer"
                onclick={() => mcStore.refreshMissions()}
                disabled={mcStore.missionsLoading}
              >
                <RefreshCw class="h-3 w-3 {mcStore.missionsLoading ? 'animate-spin' : ''}" />
                <span>Refresh</span>
              </button>
            </div>

            {#if showFilterInput}
              <div class="relative mb-2">
                <Search class="h-3.5 w-3.5 text-muted-foreground absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                <input
                  type="search"
                  value={missionFilter}
                  oninput={(e) => handleFilterInput(e.currentTarget.value)}
                  placeholder="Filter missions..."
                  aria-label="Filter missions"
                  class="w-full h-8 rounded-md border border-input bg-background pl-8 pr-3 text-[12.5px] text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-ring"
                />
              </div>
            {/if}

            {#if scopeMissions.length === 0}
              <div class="rounded-md border border-border bg-background px-3 py-2.5 text-[12.5px] text-muted-foreground flex items-center justify-between gap-2">
                <span>
                  {mcStore.missionsLoading
                    ? "Scanning missions/..."
                    : missionScope === "active"
                      ? "No active scripts in missions/."
                      : "No archived scripts found."}
                </span>
                {#if missionScope === "active" && archivedMissions.length > 0}
                  <button
                    type="button"
                    onclick={() => handleScopeChange("archived")}
                    class="text-[11.5px] text-foreground underline underline-offset-2 hover:text-zinc-300 shrink-0 cursor-pointer"
                  >
                    Browse Archived ({archivedMissions.length})
                  </button>
                {/if}
              </div>
            {:else if filteredMissions.length === 0}
              <div class="rounded-md border border-border bg-background px-3 py-2.5 text-[12.5px] text-muted-foreground">
                No missions match "{missionFilter.trim()}".
              </div>
            {:else}
              <select
                id="new-run-script"
                value={selectedScript}
                onchange={(e) => handleScriptChange(e.currentTarget.value)}
                class="w-full h-9 rounded-md border border-input bg-background px-3 text-[13px] tabular-mono text-foreground focus:outline-none focus:ring-1 focus:ring-ring"
              >
                {#each filteredMissions as m (m.path)}
                  <option value={m.path}>
                    {m.name} ({m.steps.length} {m.steps.length === 1 ? "step" : "steps"})
                  </option>
                {/each}
              </select>

              {#if currentMission}
                <div class="mt-2 rounded-sm border border-[color:var(--border-subtle)] bg-background px-3 py-2 flex flex-col gap-2">
                  <div class="flex items-start justify-between gap-3">
                    <p class="text-[12px] text-muted-foreground leading-relaxed line-clamp-2">
                      {currentMission.docstring || "No module docstring."}
                    </p>
                    <div class="flex items-center gap-1.5 shrink-0">
                      {#if currentMission.archived}
                        <Badge variant="muted" class="tabular-mono text-[10.5px] px-1.5 py-0">
                          ARCHIVED
                        </Badge>
                      {/if}
                      <Badge variant="muted" class="tabular-mono">
                        {currentMission.steps.length} {currentMission.steps.length === 1 ? "step" : "steps"}
                      </Badge>
                    </div>
                  </div>

                  {#if currentMission.report_path}
                    <div class="flex items-center justify-between gap-2 pt-1.5 border-t border-[color:var(--border-subtle)]">
                      <span class="tabular-mono text-[11px] text-muted-foreground truncate">
                        {currentMission.report_path}
                      </span>
                      <button
                        type="button"
                        onclick={handleToggleReport}
                        class="inline-flex items-center gap-1.5 h-6 px-2 rounded-sm border border-border bg-secondary/70 hover:bg-secondary text-[11.5px] text-foreground transition-colors shrink-0 cursor-pointer"
                      >
                        <FileText class="h-3 w-3" />
                        <span>{reportOpen ? "Hide Report" : "View Report"}</span>
                      </button>
                    </div>

                    {#if reportOpen}
                      <div class="rounded-xs border border-border bg-card px-3 py-2 max-h-[200px] overflow-y-auto">
                        {#if reportLoading}
                          <div class="flex items-center gap-2 py-2 text-[12px] text-muted-foreground">
                            <Loader2 class="h-3.5 w-3.5 animate-spin" />
                            <span>Loading debrief report...</span>
                          </div>
                        {:else if reportError}
                          <div class="text-[12px] text-red-300">{reportError}</div>
                        {:else if reportContent !== null}
                          <pre class="tabular-mono text-[11px] leading-relaxed text-zinc-300 whitespace-pre-wrap break-words m-0">{reportContent}</pre>
                        {/if}
                      </div>
                    {/if}
                  {/if}
                </div>
              {/if}
            {/if}
          </div>

          <div>
            <label for="new-run-from-step" class="block text-[12px] font-medium text-foreground mb-1.5">
              Starting Step <span class="tabular-mono text-muted-foreground font-normal">(--from)</span>
            </label>
            <select
              id="new-run-from-step"
              bind:value={fromStep}
              disabled={!currentMission || currentMission.steps.length === 0}
              class="w-full h-9 rounded-md border border-input bg-background px-3 text-[13px] tabular-mono text-foreground focus:outline-none focus:ring-1 focus:ring-ring disabled:opacity-45"
            >
              <option value="">Start from beginning</option>
              {#if currentMission}
                {#each currentMission.steps as step, idx (step)}
                  <option value={step}>{idx + 1}. {step}</option>
                {/each}
              {/if}
            </select>
          </div>

          <div>
            <span class="block text-[12px] font-medium text-foreground mb-2">Launch Flags</span>
            <div class="flex items-center gap-5 flex-wrap">
              <label class="inline-flex items-center gap-2 text-[13px] text-muted-foreground hover:text-foreground cursor-pointer select-none">
                <input
                  type="checkbox"
                  bind:checked={noWarp}
                  class="h-3.5 w-3.5 accent-zinc-100 cursor-pointer"
                />
                <span class="tabular-mono text-[12.5px]">--no-warp</span>
              </label>

              <label class="inline-flex items-center gap-2 text-[13px] text-muted-foreground hover:text-foreground cursor-pointer select-none">
                <input
                  type="checkbox"
                  bind:checked={verbose}
                  class="h-3.5 w-3.5 accent-zinc-100 cursor-pointer"
                />
                <span class="tabular-mono text-[12.5px]">-v</span>
              </label>

              <label class="inline-flex items-center gap-2 text-[13px] text-muted-foreground hover:text-foreground cursor-pointer select-none">
                <input
                  type="checkbox"
                  bind:checked={dryRun}
                  class="h-3.5 w-3.5 accent-zinc-100 cursor-pointer"
                />
                <span class="tabular-mono text-[12.5px]">--dry-run</span>
              </label>
            </div>
          </div>

          <div>
            <div class="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.06em] text-muted-foreground mb-1.5">
              <Terminal class="h-3.5 w-3.5" />
              <span>Command Preview</span>
            </div>
            <div
              class="rounded-sm border border-[color:var(--border-subtle)] bg-background px-3 py-2 tabular-mono text-[12px] text-zinc-300 break-all select-all"
            >
              {cliPreview}
            </div>
          </div>

          {#if errorMsg}
            <div
              class="rounded-md border border-[color:var(--status-danger-border)] bg-[color:var(--status-danger-bg)] px-3.5 py-2.5 text-[12.5px] text-red-200"
              role="alert"
            >
              {errorMsg}
            </div>
          {/if}
        </div>

        <div class="flex items-center justify-end gap-2.5 px-5 py-3.5 border-t border-border bg-card">
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={submitting}
            onclick={onclose}
          >
            Cancel
          </Button>
          <Button type="submit" variant="default" size="sm" disabled={!canLaunch}>
            <Play class="h-3.5 w-3.5" />
            <span>{submitting ? "Launching..." : "Launch in New Tab"}</span>
          </Button>
        </div>
      </form>
    </div>
  </div>
{/if}
