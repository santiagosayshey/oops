<script lang="ts">
  import { tick } from "svelte";
  import { mcStore } from "$lib/stores/mc.svelte";
  import { capcomStore, type McPaneMode } from "$lib/stores/capcom.svelte";
  import type { LogEntry, LogLevel, RunInfo, RunStatus } from "$lib/types/mc";
  import { formatMissionLabel, runDisplayName } from "$lib/utils";
  import { Button, Badge } from "$lib/components/ui";
  import CapComPanel from "$lib/components/CapComPanel.svelte";
  import BroadcastOverlay from "$lib/components/mission/BroadcastOverlay.svelte";
  import NewRunModal from "$lib/components/mission/NewRunModal.svelte";
  import LiveViewport3D from "$lib/components/mission/LiveViewport3D.svelte";
  import PhotoOpsPanel from "$lib/components/mission/PhotoOpsPanel.svelte";
  import {
    AlertTriangle,
    ArrowRight,
    Check,
    CheckCircle2,
    ChevronDown,
    Circle,
    Copy,
    FileText,
    Hand,
    Image,
    Loader2,
    PauseCircle,
    Play,
    Plus,
    RefreshCw,
    RotateCcw,
    Search,
    ShieldAlert,
    SlidersHorizontal,
    Terminal,
    X,
    XCircle,
  } from "lucide-svelte";

  type CenterMode = "logs" | "split" | "3d";
  type LogVerbosity = "EVENTS" | "INFO" | "DEBUG";

  let centerMode = $state<CenterMode>("split");
  let logVerbosity = $state<LogVerbosity>("INFO");
  let logSearch = $state<string>("");
  let autoScroll = $state<boolean>(true);
  let logScrollEl = $state<HTMLDivElement | null>(null);

  // Modal state
  let modalOpen = $state<boolean>(false);
  let modalInitialScript = $state<string | null>(null);
  let modalInitialFromStep = $state<string | null>(null);
  let modalInitialShowReport = $state<boolean>(false);

  // + New Run dropdown state
  let dropdownOpen = $state<boolean>(false);
  let dropdownScope = $state<"active" | "archived">("active");
  let dropdownFilter = $state<string>("");
  let dropdownContainerEl = $state<HTMLDivElement | null>(null);
  let launchingScript = $state<string | null>(null);

  // Inline close confirmation for active tabs
  let confirmCloseRunId = $state<string | null>(null);

  // Selected step in Left Rail for quick Resume --from <step>
  let selectedStep = $state<string | null>(null);

  // Action busy flags
  let actionBusy = $state<boolean>(false);

  // Camera reset trigger forwarded to persistent LiveViewport3D
  let viewportResetTrigger = $state<number>(0);

  // Empty-state photo_ops side panel toggle
  let emptyPhotoOpen = $state<boolean>(false);

  // 1 Hz ticker for elapsed timer
  let nowSec = $state<number>(Date.now() / 1000);
  $effect(() => {
    const id = setInterval(() => {
      nowSec = Date.now() / 1000;
    }, 1000);
    return () => clearInterval(id);
  });

  // If user toggles CapCom on from navbar/Ctrl+` while in Live 3D mode, reveal console pane
  let lastRevealSeq = capcomStore.revealSeq;
  $effect(() => {
    const seq = capcomStore.revealSeq;
    if (seq !== lastRevealSeq) {
      lastRevealSeq = seq;
      if (centerMode === "3d") {
        centerMode = "split";
      }
    }
  });

  const openRuns = $derived(mcStore.openRuns);
  const activeRun = $derived(mcStore.activeRun);
  const vessel = $derived(mcStore.displayTelemetry.vessel);
  const guidance = $derived(mcStore.displayTelemetry.guidance ?? null);
  const career = $derived(mcStore.displayTelemetry.career);
  const kspConnected = $derived(mcStore.displayTelemetry.connected);
  const warpFactor = $derived(mcStore.displayTelemetry.warp_factor);
  const physicsWarp = $derived(mcStore.displayTelemetry.physics_warp);

  const activeMissions = $derived(mcStore.activeMissions);
  const archivedMissions = $derived(mcStore.archivedMissions);
  const dropdownScopeMissions = $derived(
    dropdownScope === "active" ? activeMissions : archivedMissions,
  );
  const showDropdownFilter = $derived(
    dropdownScope === "archived" || dropdownScopeMissions.length > 10,
  );
  const filteredDropdownMissions = $derived.by(() => {
    const q = dropdownFilter.trim().toLowerCase();
    if (!q) return dropdownScopeMissions;
    return dropdownScopeMissions.filter(
      (m) =>
        m.name.toLowerCase().includes(q) ||
        m.path.toLowerCase().includes(q) ||
        (m.group ?? "").toLowerCase().includes(q) ||
        m.docstring.toLowerCase().includes(q),
    );
  });

  // Recent scripts deduplicated by script path, most recent first, max 5
  const recentScripts = $derived.by(() => {
    const sorted = [...mcStore.runs].sort((a, b) => b.started_at - a.started_at);
    const seen = new Set<string>();
    const items: Array<{
      script: string;
      scriptPath: string;
      status: RunStatus;
      stepCount: number;
      reportPath: string | null;
    }> = [];
    for (const run of sorted) {
      const key = run.script_path || run.script;
      if (seen.has(key)) continue;
      seen.add(key);
      const missionInfo = mcStore.missions.find(
        (m) => m.path === run.script_path || m.name === run.script,
      );
      items.push({
        script: missionInfo?.name || runDisplayName(run),
        scriptPath: missionInfo ? missionInfo.path : key,
        status: run.status,
        stepCount: missionInfo ? missionInfo.steps.length : run.steps.length,
        reportPath: missionInfo?.report_path ?? null,
      });
      if (items.length >= 5) break;
    }
    return items;
  });

  // Reset selected step & close confirmation when switching active run
  $effect(() => {
    const runId = activeRun?.run_id ?? null;
    selectedStep = null;
    if (confirmCloseRunId && !openRuns.some((r) => r.run_id === confirmCloseRunId)) {
      confirmCloseRunId = null;
    }
    void runId;
  });

  const activeLogs = $derived<LogEntry[]>(
    activeRun ? (mcStore.logsByRun[activeRun.run_id] ?? []) : [],
  );

  const filteredLogs = $derived.by(() => {
    const q = logSearch.trim().toLowerCase();
    return activeLogs.filter((entry) => {
      if (logVerbosity === "INFO" && entry.level === "DEBUG") return false;
      if (
        logVerbosity === "EVENTS" &&
        (entry.level === "DEBUG" || (entry.level === "INFO" && !isStepLogLine(entry)))
      ) {
        return false;
      }
      if (!q) return true;
      return (
        entry.message.toLowerCase().includes(q) ||
        entry.source.toLowerCase().includes(q) ||
        entry.level.toLowerCase().includes(q)
      );
    });
  });

  // Auto-scroll log container when new filtered log lines arrive
  $effect(() => {
    const count = filteredLogs.length;
    const el = logScrollEl;
    const shouldScroll = autoScroll && centerMode !== "3d" && capcomStore.mcPaneMode !== "capcom";
    if (!shouldScroll || !el || count === 0) return;
    void tick().then(() => {
      if (logScrollEl) {
        logScrollEl.scrollTop = logScrollEl.scrollHeight;
      }
    });
  });

  function handleLogScroll() {
    if (!logScrollEl) return;
    const distFromBottom =
      logScrollEl.scrollHeight - logScrollEl.scrollTop - logScrollEl.clientHeight;
    if (distFromBottom > 48 && autoScroll) {
      autoScroll = false;
    } else if (distFromBottom <= 12 && !autoScroll) {
      autoScroll = true;
    }
  }

  function openNewRunModal(
    script: string | null = null,
    fromStep: string | null = null,
    showReport = false,
  ) {
    dropdownOpen = false;
    modalInitialScript = script;
    modalInitialFromStep = fromStep;
    modalInitialShowReport = showReport;
    modalOpen = true;
  }

  function toggleNewRunDropdown() {
    const next = !dropdownOpen;
    dropdownOpen = next;
    if (next) {
      dropdownScope = "active";
      dropdownFilter = "";
      if (mcStore.missions.length === 0 && !mcStore.missionsLoading) {
        void mcStore.refreshMissions();
      }
    }
  }

  async function handleQuickLaunch(scriptName: string) {
    dropdownOpen = false;
    if (mcStore.hasRunningMission) {
      openNewRunModal(scriptName, null);
      return;
    }
    if (launchingScript) return;
    launchingScript = scriptName;
    try {
      const result = await mcStore.startRun({ script: scriptName });
      if (!result.ok) {
        if (result.status === 409) {
          openNewRunModal(scriptName, null);
        } else {
          mcStore.pushToast(result.detail, "danger");
        }
      }
    } finally {
      launchingScript = null;
    }
  }

  function handleWindowPointerDown(e: PointerEvent) {
    if (!dropdownOpen) return;
    const target = e.target;
    if (dropdownContainerEl && target instanceof Node && !dropdownContainerEl.contains(target)) {
      dropdownOpen = false;
    }
  }

  function isActiveStatus(status: RunStatus): boolean {
    return status === "RUNNING" || status === "HANDOVER" || status === "MANUAL";
  }

  function formatScriptLabel(scriptPath: string): string {
    const match = mcStore.missions.find((m) => m.path === scriptPath);
    if (match?.name) return match.name;
    return formatMissionLabel(scriptPath) || scriptPath;
  }

  const handoverNextScript = $derived(activeRun?.handover_next_script ?? null);
  const existingNextRun = $derived.by<RunInfo | null>(() => {
    if (!handoverNextScript || !activeRun) return null;
    return (
      openRuns.find(
        (r) =>
          r.run_id !== activeRun.run_id &&
          r.script_path === handoverNextScript &&
          isActiveStatus(r.status),
      ) ?? null
    );
  });

  function statusBadgeVariant(status: RunStatus): "go" | "warn" | "danger" | "muted" {
    if (status === "RUNNING") return "go";
    if (status === "HANDOVER" || status === "MANUAL") return "warn";
    if (status === "ABORTED" || status === "ERROR") return "danger";
    return "muted";
  }

  function statusDotClass(status: RunStatus): string {
    if (status === "RUNNING") return "bg-[var(--status-go)]";
    if (status === "HANDOVER" || status === "MANUAL") return "bg-[var(--status-warn)]";
    if (status === "ABORTED" || status === "ERROR") return "bg-[var(--status-danger)]";
    return "bg-zinc-500";
  }

  async function handleTabCloseClick(e: MouseEvent, run: RunInfo) {
    e.stopPropagation();
    if (!isActiveStatus(run.status)) {
      await mcStore.closeRun(run.run_id, false);
      return;
    }
    confirmCloseRunId = run.run_id;
  }

  async function confirmForceClose(runId: string) {
    confirmCloseRunId = null;
    await mcStore.closeRun(runId, true);
  }

  async function handleContinue() {
    if (!activeRun || actionBusy) return;
    actionBusy = true;
    await mcStore.continueRun(activeRun.run_id);
    actionBusy = false;
  }

  async function handleTakeControl() {
    if (!activeRun || actionBusy) return;
    actionBusy = true;
    await mcStore.takeControl(activeRun.run_id);
    actionBusy = false;
  }

  async function handleGiveBack(fromStep?: string | null) {
    if (!activeRun || actionBusy) return;
    actionBusy = true;
    await mcStore.giveBack(activeRun.run_id, fromStep ?? activeRun.current_step ?? null);
    actionBusy = false;
  }

  async function handleAbort() {
    if (!activeRun || actionBusy) return;
    actionBusy = true;
    await mcStore.abortRun(activeRun.run_id);
    actionBusy = false;
  }

  async function handleDisarmOnly() {
    if (actionBusy) return;
    actionBusy = true;
    await mcStore.disarmVessel();
    actionBusy = false;
  }

  async function copyLogPath(path: string) {
    try {
      await navigator.clipboard.writeText(path);
      mcStore.pushToast(`Copied ${path}`, "default", 2600);
    } catch {
      mcStore.pushToast(path, "default", 3600);
    }
  }

  // Escape closes dropdown or exits Broadcast Mode; B toggles Broadcast Mode; Enter continues HANDOVER
  function handleWindowKeydown(e: KeyboardEvent) {
    if (modalOpen || mcStore.lightboxPhotoId) return;

    const target = e.target as HTMLElement | null;
    if (target?.closest("[data-capcom-terminal], .xterm")) {
      return;
    }

    const isEditable = Boolean(
      target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable),
    );

    if (e.key === "Escape") {
      if (dropdownOpen) {
        e.preventDefault();
        dropdownOpen = false;
        return;
      }
      if (mcStore.broadcastMode) {
        e.preventDefault();
        mcStore.setBroadcastMode(false);
        return;
      }
    }

    if (
      !isEditable &&
      !dropdownOpen &&
      !e.ctrlKey &&
      !e.metaKey &&
      !e.altKey &&
      e.key.toLowerCase() === "b"
    ) {
      e.preventDefault();
      mcStore.toggleBroadcastMode();
      return;
    }

    if (dropdownOpen) return;
    if (e.key !== "Enter") return;
    if (!activeRun || activeRun.status !== "HANDOVER") return;

    if (target) {
      const tag = target.tagName;
      if (isEditable || tag === "BUTTON" || tag === "A") {
        return;
      }
    }

    e.preventDefault();
    void handleContinue();
  }

  function stepState(run: RunInfo, step: string): "done" | "running" | "handover" | "manual" | "aborted" | "pending" {
    const isCurrent = run.current_step === step;
    if (isCurrent) {
      if (run.status === "RUNNING") return "running";
      if (run.status === "HANDOVER") return "handover";
      if (run.status === "MANUAL") return "manual";
      if (run.status === "ABORTED" || run.status === "ERROR") return "aborted";
      if (run.status === "DONE") return "done";
    }
    if (run.steps_seen.includes(step)) {
      return "done";
    }
    return "pending";
  }

  function stepProgressLabel(run: RunInfo): string {
    if (run.steps.length === 0) return "0 / 0";
    const seenCount = run.steps.filter((s) => run.steps_seen.includes(s)).length;
    return `${seenCount} / ${run.steps.length}`;
  }

  function formatAlt(meters: number): { value: string; unit: string } {
    if (!Number.isFinite(meters)) return { value: "—", unit: "" };
    const abs = Math.abs(meters);
    if (abs >= 1_000_000) {
      return { value: (meters / 1_000_000).toFixed(2), unit: "Mm" };
    }
    if (abs >= 10_000) {
      return { value: (meters / 1_000).toFixed(1), unit: "km" };
    }
    if (abs >= 1_000) {
      return { value: (meters / 1_000).toFixed(2), unit: "km" };
    }
    return { value: Math.round(meters).toLocaleString(), unit: "m" };
  }

  function formatCountdown(sec: number): string {
    if (!Number.isFinite(sec) || sec < 0 || sec > 365 * 86400) return "—";
    const total = Math.floor(sec);
    const days = Math.floor(total / 86400);
    const hrs = Math.floor((total % 86400) / 3600);
    const mins = Math.floor((total % 3600) / 60);
    const secs = total % 60;
    const hh = String(hrs).padStart(2, "0");
    const mm = String(mins).padStart(2, "0");
    const ss = String(secs).padStart(2, "0");
    return days > 0 ? `${days}d ${hh}:${mm}:${ss}` : `${hh}:${mm}:${ss}`;
  }

  function formatElapsed(startedAt: number, endedAt: number | null, now: number): string {
    if (!startedAt) return "00:00:00";
    const end = endedAt ?? now;
    const diff = Math.max(0, Math.floor(end - startedAt));
    const hrs = Math.floor(diff / 3600);
    const mins = Math.floor((diff % 3600) / 60);
    const secs = diff % 60;
    return `${String(hrs).padStart(2, "0")}:${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
  }

  function formatSpeed(ms: number, signed = false): string {
    if (!Number.isFinite(ms)) return "—";
    const prefix = signed && ms > 0.05 ? "+" : "";
    const formatted = Math.abs(ms) >= 1000 ? ms.toFixed(0) : ms.toFixed(1);
    return `${prefix}${formatted}`;
  }

  function formatFunds(n: number): string {
    if (!Number.isFinite(n)) return "$0";
    return `$${Math.round(n).toLocaleString()}`;
  }

  function signalBarCount(strength: number): number {
    if (!Number.isFinite(strength) || strength <= 0.01) return 0;
    if (strength >= 0.75) return 4;
    if (strength >= 0.5) return 3;
    if (strength >= 0.25) return 2;
    return 1;
  }

  function isStepLogLine(entry: LogEntry): boolean {
    return entry.message.includes("[STEP]") || entry.message.startsWith("===");
  }

  function logBadgeClass(level: LogLevel, stepRow: boolean): string {
    switch (level) {
      case "PROMPT":
        return "bg-sky-500/20 text-sky-300 border border-sky-500/40";
      case "SAFE":
        return "bg-emerald-500/20 text-emerald-300 border border-emerald-500/40";
      case "ABORT":
        return "bg-fuchsia-500/20 text-fuchsia-300 border border-fuchsia-500/40";
      case "ERROR":
        return "bg-red-500/20 text-red-300 border border-red-500/40";
      case "WARN":
        return "bg-amber-500/20 text-amber-300 border border-amber-500/40";
      case "DEBUG":
        return "text-zinc-500";
      default:
        return stepRow ? "text-zinc-100" : "text-zinc-400";
    }
  }

  function logMessageClass(level: LogLevel, stepRow: boolean): string {
    switch (level) {
      case "PROMPT":
        return "text-sky-200";
      case "SAFE":
        return "text-emerald-200";
      case "ABORT":
        return "text-fuchsia-200 font-medium";
      case "ERROR":
        return "text-red-300";
      case "WARN":
        return "text-amber-200";
      case "DEBUG":
        return "text-zinc-400";
      default:
        return stepRow ? "text-foreground font-semibold" : "text-zinc-200";
    }
  }

  const confirmingRun = $derived(
    confirmCloseRunId ? openRuns.find((r) => r.run_id === confirmCloseRunId) ?? null : null,
  );

  const consolePaneOptions: ReadonlyArray<{ id: McPaneMode; label: string }> = [
    { id: "logs", label: "Logs" },
    { id: "capcom", label: "CapCom" },
    { id: "split", label: "Logs + CapCom" },
    { id: "photos", label: "Photo Ops" },
  ];
</script>

<svelte:window onkeydown={handleWindowKeydown} onpointerdown={handleWindowPointerDown} />

{#snippet consolePaneToggle()}
  <div
    class="inline-flex items-center rounded-sm border border-border bg-background p-0.5 shrink-0"
    role="group"
    aria-label="Console pane mode"
  >
    {#each consolePaneOptions as opt (opt.id)}
      <button
        type="button"
        onclick={() => {
          capcomStore.setMcPaneMode(opt.id);
          if (opt.id === "photos") void mcStore.refreshPhotos(mcStore.photosScope);
        }}
        class="h-6 px-2 rounded-xs text-[11.5px] font-medium whitespace-nowrap transition-colors cursor-pointer inline-flex items-center gap-1 {capcomStore.mcPaneMode === opt.id
          ? 'bg-secondary text-foreground'
          : 'text-muted-foreground hover:text-foreground'}"
        aria-pressed={capcomStore.mcPaneMode === opt.id}
      >
        <span>{opt.label}</span>
        {#if opt.id === "photos" && mcStore.photos.length > 0}
          <span class="tabular-mono text-[10px] text-muted-foreground">({mcStore.photos.length})</span>
        {/if}
      </button>
    {/each}
  </div>
{/snippet}

{#snippet newRunDropdown(size: "default" | "sm")}
  <div class="relative" bind:this={dropdownContainerEl}>
    <Button
      variant="default"
      {size}
      onclick={toggleNewRunDropdown}
      aria-haspopup="menu"
      aria-expanded={dropdownOpen}
      disabled={Boolean(launchingScript)}
    >
      <Plus class={size === "sm" ? "h-3.5 w-3.5" : "h-4 w-4"} />
      <span>New Run</span>
      <ChevronDown
        class="{size === 'sm' ? 'h-3.5 w-3.5' : 'h-4 w-4'} opacity-75 transition-transform duration-150 {dropdownOpen
          ? 'rotate-180'
          : ''}"
      />
    </Button>

    {#if dropdownOpen}
      <div
        role="menu"
        aria-label="Start mission run"
        class="absolute right-0 top-full mt-1.5 z-40 w-[336px] rounded-md border border-border bg-popover text-popover-foreground shadow-xl py-1"
      >
        {#if recentScripts.length > 0}
          <div class="px-2.5 pt-1.5 pb-1 text-[10.5px] font-semibold uppercase tracking-[0.07em] text-muted-foreground">
            Recent
          </div>
          <div class="px-1 flex flex-col gap-0.5">
            {#each recentScripts as item (item.scriptPath)}
              <div
                class="group flex items-center gap-0.5 rounded-sm hover:bg-secondary transition-colors"
              >
                <button
                  type="button"
                  role="menuitem"
                  onclick={() => handleQuickLaunch(item.scriptPath)}
                  title={mcStore.hasRunningMission
                    ? `Opens concurrency guard for ${item.script}`
                    : `Launch ${item.script} immediately`}
                  class="flex-1 min-w-0 flex items-center justify-between gap-2 px-2 py-1.5 text-left cursor-pointer focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring rounded-sm"
                >
                  <span class="flex items-center gap-2 min-w-0">
                    <span class="h-1.5 w-1.5 rounded-full shrink-0 {statusDotClass(item.status)}"></span>
                    <span class="tabular-mono text-[12.5px] font-medium text-foreground truncate">
                      {item.script}
                    </span>
                  </span>
                  <span class="tabular-mono text-[11px] text-muted-foreground shrink-0">
                    {item.stepCount} {item.stepCount === 1 ? "step" : "steps"}
                  </span>
                </button>
                {#if item.reportPath}
                  <button
                    type="button"
                    onclick={() => openNewRunModal(item.scriptPath, null, true)}
                    title="View report ({item.reportPath})"
                    aria-label="View report for {item.script}"
                    class="shrink-0 inline-flex items-center justify-center h-7 w-7 rounded-sm text-muted-foreground hover:text-foreground hover:bg-accent transition-colors cursor-pointer"
                  >
                    <FileText class="h-3.5 w-3.5" />
                  </button>
                {/if}
                <button
                  type="button"
                  onclick={() => openNewRunModal(item.scriptPath, null, false)}
                  title="Configure {item.script} (--from, flags)"
                  aria-label="Configure {item.script}"
                  class="shrink-0 inline-flex items-center justify-center h-7 w-7 mr-0.5 rounded-sm text-muted-foreground hover:text-foreground hover:bg-accent transition-colors cursor-pointer"
                >
                  <SlidersHorizontal class="h-3.5 w-3.5" />
                </button>
              </div>
            {/each}
          </div>
          <div class="my-1 border-t border-border"></div>
        {/if}

        <div class="px-2.5 pt-1.5 pb-1.5 flex items-center justify-between gap-2">
          <div
            class="inline-flex items-center rounded-sm border border-border bg-background p-0.5"
            role="group"
            aria-label="Mission scope"
          >
            <button
              type="button"
              onclick={() => {
                dropdownScope = "active";
                dropdownFilter = "";
              }}
              aria-pressed={dropdownScope === "active"}
              class="h-6 px-2 rounded-xs text-[11px] font-medium tabular-mono whitespace-nowrap transition-colors cursor-pointer {dropdownScope === 'active'
                ? 'bg-secondary text-foreground'
                : 'text-muted-foreground hover:text-foreground'}"
            >
              Active ({activeMissions.length})
            </button>
            <button
              type="button"
              onclick={() => {
                dropdownScope = "archived";
                dropdownFilter = "";
              }}
              aria-pressed={dropdownScope === "archived"}
              class="h-6 px-2 rounded-xs text-[11px] font-medium tabular-mono whitespace-nowrap transition-colors cursor-pointer {dropdownScope === 'archived'
                ? 'bg-secondary text-foreground'
                : 'text-muted-foreground hover:text-foreground'}"
            >
              Archived ({archivedMissions.length})
            </button>
          </div>
          <span class="tabular-mono text-[10.5px] text-zinc-500">missions/</span>
        </div>

        {#if showDropdownFilter}
          <div class="px-2 pb-1.5">
            <div class="relative">
              <Search class="h-3.5 w-3.5 text-muted-foreground absolute left-2 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                type="search"
                bind:value={dropdownFilter}
                placeholder="Filter missions..."
                aria-label="Filter missions"
                class="w-full h-7 rounded-sm border border-input bg-background pl-7 pr-2 text-[12px] text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-ring"
              />
            </div>
          </div>
        {/if}

        {#if dropdownScopeMissions.length === 0}
          <div class="px-3 py-2 text-[12px] text-muted-foreground">
            {mcStore.missionsLoading
              ? "Scanning missions/..."
              : dropdownScope === "active"
                ? "No active scripts in missions/"
                : "No archived scripts found"}
          </div>
        {:else if filteredDropdownMissions.length === 0}
          <div class="px-3 py-2 text-[12px] text-muted-foreground">
            No missions match "{dropdownFilter.trim()}"
          </div>
        {:else}
          <div class="px-1 max-h-[240px] overflow-y-auto flex flex-col gap-0.5">
            {#each filteredDropdownMissions as m (m.path)}
              <div
                class="group flex items-center gap-0.5 rounded-sm hover:bg-secondary transition-colors"
              >
                <button
                  type="button"
                  role="menuitem"
                  onclick={() => handleQuickLaunch(m.path)}
                  title={mcStore.hasRunningMission
                    ? `Opens concurrency guard for ${m.name}`
                    : `Launch ${m.name} immediately`}
                  class="flex-1 min-w-0 flex items-center justify-between gap-2 px-2 py-1.5 text-left cursor-pointer focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring rounded-sm"
                >
                  <span class="tabular-mono text-[12.5px] font-medium text-foreground truncate">
                    {m.name}
                  </span>
                  <span class="tabular-mono text-[11px] text-muted-foreground shrink-0">
                    {m.steps.length} {m.steps.length === 1 ? "step" : "steps"}
                  </span>
                </button>
                {#if m.report_path}
                  <button
                    type="button"
                    onclick={() => openNewRunModal(m.path, null, true)}
                    title="View report ({m.report_path})"
                    aria-label="View report for {m.name}"
                    class="shrink-0 inline-flex items-center justify-center h-7 w-7 rounded-sm text-muted-foreground hover:text-foreground hover:bg-accent transition-colors cursor-pointer"
                  >
                    <FileText class="h-3.5 w-3.5" />
                  </button>
                {/if}
                <button
                  type="button"
                  onclick={() => openNewRunModal(m.path, null, false)}
                  title="Configure {m.name} (--from, flags)"
                  aria-label="Configure {m.name}"
                  class="shrink-0 inline-flex items-center justify-center h-7 w-7 mr-0.5 rounded-sm text-muted-foreground hover:text-foreground hover:bg-accent transition-colors cursor-pointer"
                >
                  <SlidersHorizontal class="h-3.5 w-3.5" />
                </button>
              </div>
            {/each}
          </div>
        {/if}

        <div class="my-1 border-t border-border"></div>

        <div class="px-1">
          <button
            type="button"
            role="menuitem"
            onclick={() => openNewRunModal(null, null, false)}
            class="w-full flex items-center gap-2 px-2 py-1.5 rounded-sm text-left text-[12.5px] text-muted-foreground hover:text-foreground hover:bg-secondary transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
          >
            <SlidersHorizontal class="h-3.5 w-3.5 shrink-0" />
            <span>Configure run (--from, flags)…</span>
          </button>
        </div>
      </div>
    {/if}
  </div>
{/snippet}

{#snippet telemetryRail(run: RunInfo | null)}
  <aside
    class="w-[328px] shrink-0 border-l border-border bg-card flex flex-col min-h-0"
    aria-label="Active vessel telemetry"
  >
    <!-- Active Vessel Header -->
    <div class="px-5 py-4 border-b border-[color:var(--border-subtle)] shrink-0">
      <div class="flex items-center justify-between gap-2 mb-1.5">
        <span class="text-[11px] font-semibold uppercase tracking-[0.07em] text-muted-foreground">
          Active Vessel
        </span>
        <div class="flex items-center gap-1.5">
          {#if kspConnected && warpFactor > 1}
            <Badge variant="warn" class="tabular-mono">
              {warpFactor}×{physicsWarp ? " PHYS" : ""}
            </Badge>
          {/if}
          {#if !kspConnected}
            <Badge variant="muted">OFFLINE</Badge>
          {:else if run?.status === "RUNNING"}
            <Badge variant="go">
              <span class="h-1.5 w-1.5 rounded-full bg-[var(--status-go)]"></span>
              AUTOPILOT
            </Badge>
          {:else if run?.status === "HANDOVER"}
            <Badge variant="warn">
              <span class="h-1.5 w-1.5 rounded-full bg-[var(--status-warn)]"></span>
              HANDOVER
            </Badge>
          {:else if run?.status === "MANUAL"}
            <Badge variant="warn">
              <span class="h-1.5 w-1.5 rounded-full bg-[var(--status-warn)]"></span>
              MANUAL
            </Badge>
          {:else}
            <Badge variant="default">STANDBY</Badge>
          {/if}
        </div>
      </div>

      {#if vessel}
        <h2 class="text-[16px] font-semibold tracking-tight text-foreground truncate" title={vessel.name}>
          {vessel.name}
        </h2>
        <div class="mt-0.5 text-[12.5px] text-muted-foreground truncate">
          {vessel.body} · {vessel.situation}{vessel.biome ? ` · ${vessel.biome}` : ""}
        </div>

        <!-- Live Atmospheric Guidance & Warp Permission Badge -->
        {#if guidance}
          <div
            class="mt-2.5 flex flex-col gap-1.5 px-2.5 py-2 rounded-sm border bg-background {guidance.warp_ok
              ? 'border-[color:var(--status-go-border)]'
              : 'border-[color:var(--status-warn-border)]'}"
            aria-label="Active flight guidance and warp permission"
          >
            <div class="flex items-center justify-between gap-2 min-w-0">
              <span
                class="text-[11px] font-semibold uppercase tracking-[0.06em] text-foreground truncate"
                title={guidance.phase}
              >
                {guidance.phase}
              </span>
              <span
                class="h-1.5 w-1.5 rounded-full shrink-0 {guidance.warp_ok
                  ? 'bg-[var(--status-go)]'
                  : 'bg-[var(--status-warn)]'}"
              ></span>
            </div>
            <div
              class="flex items-center min-w-0"
              title={guidance.warp_ok
                ? `WARP OK (up to ${guidance.max_warp}x)`
                : guidance.warp_reason
                  ? `1x LOCKED — ${guidance.warp_reason}`
                  : "1x LOCKED"}
            >
              {#if guidance.warp_ok}
                <Badge variant="go" class="tabular-mono text-[10.5px] px-1.5 py-0 h-[19px]">
                  WARP OK (up to {guidance.max_warp}x)
                </Badge>
              {:else}
                <Badge
                  variant="warn"
                  class="tabular-mono text-[10.5px] px-1.5 py-0 h-[19px] max-w-full truncate"
                >
                  1x LOCKED{guidance.warp_reason ? ` — ${guidance.warp_reason}` : ""}
                </Badge>
              {/if}
            </div>
          </div>
        {/if}

        <!-- CommNet Bar -->
        {@const bars = signalBarCount(vessel.signal_strength)}
        {@const pct = Math.round(Math.max(0, Math.min(1, vessel.signal_strength)) * 100)}
        <div
          class="mt-3 flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-sm border border-[color:var(--border-subtle)] bg-background text-[12px]"
        >
          <div class="flex items-center gap-2">
            <div class="inline-flex items-end gap-[2.5px] h-3" aria-hidden="true">
              {#each [4, 7, 10, 12] as h, idx (h)}
                <span
                  class="w-[3px] rounded-[1px] {idx < bars
                    ? bars >= 2
                      ? 'bg-[var(--status-go)]'
                      : 'bg-[var(--status-warn)]'
                    : 'bg-zinc-700'}"
                  style="height: {h}px;"
                ></span>
              {/each}
            </div>
            <span class="tabular-mono text-foreground font-medium">{pct}%</span>
          </div>
          <span class="text-muted-foreground truncate text-[11.5px]">
            {vessel.comm_control_state || (pct > 0 ? "CommNet Link" : "No Signal")}
          </span>
        </div>
      {:else}
        <h2 class="text-[15.5px] font-semibold tracking-tight text-muted-foreground">
          {kspConnected ? "No Active Flight Vessel" : "KSP Disconnected"}
        </h2>
        <div class="mt-0.5 text-[12.5px] text-muted-foreground">
          {kspConnected ? `Scene: ${mcStore.displayTelemetry.scene}` : "Connect KSP + kRPC to stream live telemetry"}
        </div>
      {/if}
    </div>

    <!-- Scrollable Telemetry Body -->
    <div class="flex-1 min-h-0 overflow-y-auto px-5 py-4 flex flex-col gap-5">
      {#if vessel}
        {@const ap = formatAlt(vessel.apoapsis_m)}
        {@const pe = formatAlt(vessel.periapsis_m)}
        {@const agl = formatAlt(vessel.alt_agl_m)}
        {@const asl = formatAlt(vessel.alt_asl_m)}

        <div>
          <div class="text-[11px] font-semibold uppercase tracking-[0.07em] text-muted-foreground mb-2.5">
            Flight Telemetry
          </div>
          <div class="grid grid-cols-2 gap-2.5">
            <!-- Separate APOAPSIS Card -->
            <div class="rounded-sm border border-[color:var(--border-subtle)] bg-background px-3 py-2.5">
              <div class="text-[10.5px] font-semibold uppercase tracking-[0.06em] text-muted-foreground">
                APOAPSIS
              </div>
              <div class="mt-1 tabular-mono text-[14.5px] font-semibold text-foreground truncate">
                {ap.value}<span class="ml-1 text-[11.5px] font-normal text-muted-foreground">{ap.unit}</span>
              </div>
              <div class="mt-1 tabular-mono text-[11px] text-muted-foreground truncate">
                T-Ap {formatCountdown(vessel.time_to_apoapsis_s)}
              </div>
            </div>

            <!-- Separate PERIAPSIS Card -->
            <div class="rounded-sm border border-[color:var(--border-subtle)] bg-background px-3 py-2.5">
              <div class="text-[10.5px] font-semibold uppercase tracking-[0.06em] text-muted-foreground">
                PERIAPSIS
              </div>
              <div class="mt-1 tabular-mono text-[14.5px] font-semibold text-foreground truncate">
                {pe.value}<span class="ml-1 text-[11.5px] font-normal text-muted-foreground">{pe.unit}</span>
              </div>
              <div class="mt-1 tabular-mono text-[11px] text-muted-foreground truncate">
                T-Pe {formatCountdown(vessel.time_to_periapsis_s)}
              </div>
            </div>

            <!-- ALT (AGL) -->
            <div class="rounded-sm border border-[color:var(--border-subtle)] bg-background px-3 py-2.5">
              <div class="text-[10.5px] font-semibold uppercase tracking-[0.06em] text-muted-foreground">
                ALT (AGL)
              </div>
              <div class="mt-1 tabular-mono text-[14px] font-semibold text-foreground truncate">
                {agl.value}<span class="ml-1 text-[11.5px] font-normal text-muted-foreground">{agl.unit}</span>
              </div>
              <div class="mt-0.5 tabular-mono text-[11px] text-muted-foreground truncate">
                ASL {asl.value}{asl.unit}
              </div>
            </div>

            <!-- SURF VEL -->
            <div class="rounded-sm border border-[color:var(--border-subtle)] bg-background px-3 py-2.5">
              <div class="text-[10.5px] font-semibold uppercase tracking-[0.06em] text-muted-foreground">
                SURF VEL
              </div>
              <div class="mt-1 tabular-mono text-[14px] font-semibold text-foreground truncate">
                {formatSpeed(vessel.surf_speed_ms)}<span class="ml-1 text-[11.5px] font-normal text-muted-foreground">m/s</span>
              </div>
              <div class="mt-0.5 tabular-mono text-[11px] text-muted-foreground truncate">
                Orb {formatSpeed(vessel.orb_speed_ms)} m/s
              </div>
            </div>

            <!-- VERT SPD -->
            <div class="rounded-sm border border-[color:var(--border-subtle)] bg-background px-3 py-2.5">
              <div class="text-[10.5px] font-semibold uppercase tracking-[0.06em] text-muted-foreground">
                VERT SPD
              </div>
              <div class="mt-1 tabular-mono text-[14px] font-semibold text-foreground truncate">
                {formatSpeed(vessel.vert_speed_ms, true)}<span class="ml-1 text-[11.5px] font-normal text-muted-foreground">m/s</span>
              </div>
              <div class="mt-0.5 tabular-mono text-[11px] text-muted-foreground truncate">
                Inc {vessel.inclination_deg.toFixed(1)}°
              </div>
            </div>

            <!-- STAGE Δv -->
            <div class="rounded-sm border border-[color:var(--border-subtle)] bg-background px-3 py-2.5">
              <div class="text-[10.5px] font-semibold uppercase tracking-[0.06em] text-muted-foreground">
                STAGE Δv
              </div>
              <div class="mt-1 tabular-mono text-[14px] font-semibold text-foreground truncate">
                {#if vessel.stage_dv_ms !== null}
                  {Math.round(vessel.stage_dv_ms).toLocaleString()}<span class="ml-1 text-[11.5px] font-normal text-muted-foreground">m/s</span>
                {:else}
                  —
                {/if}
              </div>
              <div class="mt-0.5 tabular-mono text-[11px] text-muted-foreground truncate">
                {#if vessel.total_dv_ms !== null}
                  Tot {Math.round(vessel.total_dv_ms).toLocaleString()} m/s
                {:else}
                  Stage {vessel.current_stage}
                {/if}
              </div>
            </div>

            <!-- LOCAL TWR -->
            <div class="rounded-sm border border-[color:var(--border-subtle)] bg-background px-3 py-2.5">
              <div class="text-[10.5px] font-semibold uppercase tracking-[0.06em] text-muted-foreground">
                LOCAL TWR
              </div>
              <div class="mt-1 tabular-mono text-[14px] font-semibold text-foreground truncate">
                {vessel.local_twr !== null ? vessel.local_twr.toFixed(2) : "—"}
              </div>
              <div class="mt-0.5 tabular-mono text-[11px] text-muted-foreground truncate">
                Stage {vessel.current_stage}
              </div>
            </div>

            <!-- THROTTLE / PITCH -->
            <div class="rounded-sm border border-[color:var(--border-subtle)] bg-background px-3 py-2.5">
              <div class="text-[10.5px] font-semibold uppercase tracking-[0.06em] text-muted-foreground">
                THROTTLE / PITCH
              </div>
              <div class="mt-1 tabular-mono text-[14px] font-semibold text-foreground truncate">
                {Math.round(vessel.throttle * 100)}%
                <span class="text-muted-foreground font-normal">/</span>
                {vessel.pitch_deg >= 0 ? "+" : ""}{vessel.pitch_deg.toFixed(1)}°
              </div>
              <div class="mt-0.5 tabular-mono text-[11px] text-muted-foreground truncate">
                Hdg {Math.round(vessel.heading_deg)}° · Roll {Math.round(vessel.roll_deg)}°
              </div>
            </div>
          </div>
        </div>

        <!-- Resources -->
        {#if vessel.resources.length > 0}
          <div>
            <div class="text-[11px] font-semibold uppercase tracking-[0.07em] text-muted-foreground mb-2.5">
              Resources
            </div>
            <div class="flex flex-col gap-3">
              {#each vessel.resources as res (res.name)}
                {@const pct = res.max_amount > 0 ? Math.max(0, Math.min(100, (res.amount / res.max_amount) * 100)) : 0}
                <div class="flex flex-col gap-1.5">
                  <div class="flex items-baseline justify-between gap-2 text-[12px]">
                    <span class="text-foreground font-medium truncate">{res.label || res.name}</span>
                    <span class="tabular-mono text-[11.5px] text-muted-foreground shrink-0">
                      {Math.round(res.amount).toLocaleString()} / {Math.round(res.max_amount).toLocaleString()} ({Math.round(pct)}%)
                    </span>
                  </div>
                  <div class="h-1.5 w-full rounded-xs bg-secondary overflow-hidden">
                    <div
                      class="h-full transition-[width] duration-300 {pct <= 5
                        ? 'bg-[var(--status-danger)]'
                        : pct <= 15
                          ? 'bg-[var(--status-warn)]'
                          : 'bg-zinc-300'}"
                      style="width: {pct.toFixed(1)}%;"
                    ></div>
                  </div>
                </div>
              {/each}
            </div>
          </div>
        {/if}
      {:else}
        <div class="rounded-sm border border-[color:var(--border-subtle)] bg-background p-4 text-[12.5px] text-muted-foreground leading-relaxed">
          {kspConnected
            ? "Switch to Flight scene in KSP to view live orbital, surface, and propellant telemetry."
            : "Live telemetry appears here when KSP is running with the kRPC server active."}
        </div>
      {/if}
    </div>

    <!-- Pinned Bottom Safety Action Footer -->
    <div class="shrink-0 border-t border-border bg-background px-5 py-3.5 flex flex-col gap-2.5">
      <div class="flex items-center justify-between text-[11px] text-muted-foreground">
        <span class="uppercase tracking-[0.06em] font-semibold">Flight Safety</span>
        <span class="tabular-mono">
          {#if run?.status === "RUNNING"}
            FSW Active
          {:else if run?.status === "HANDOVER"}
            Awaiting Enter
          {:else if run?.status === "MANUAL"}
            Manual Override
          {:else if run?.status === "ABORTED"}
            Aborted · Safe
          {:else if kspConnected}
            kRPC Ready
          {:else}
            Offline
          {/if}
        </span>
      </div>

      {#if run}
        <div class="flex flex-col gap-2">
          {#if run.status === "MANUAL"}
            <Button
              variant="warn"
              size="sm"
              class="w-full"
              disabled={actionBusy}
              onclick={() => handleGiveBack(selectedStep)}
            >
              <Play class="h-3.5 w-3.5" />
              <span>{selectedStep ? `Give Back (--from ${selectedStep})` : "Give Back"}</span>
            </Button>
          {:else if run.status === "RUNNING" || run.status === "HANDOVER"}
            <Button
              variant="secondary"
              size="sm"
              class="w-full"
              disabled={actionBusy}
              onclick={handleTakeControl}
            >
              <Hand class="h-3.5 w-3.5" />
              <span>Take Control</span>
            </Button>
          {/if}

          <Button
            variant="destructive"
            size="sm"
            class="w-full"
            disabled={actionBusy || !isActiveStatus(run.status)}
            onclick={handleAbort}
          >
            <ShieldAlert class="h-3.5 w-3.5" />
            <span>Abort &amp; Safe</span>
          </Button>
        </div>
      {:else if kspConnected}
        <Button
          variant="destructive"
          size="sm"
          class="w-full"
          disabled={actionBusy}
          onclick={handleDisarmOnly}
        >
          <ShieldAlert class="h-3.5 w-3.5" />
          <span>Disarm Autopilots</span>
        </Button>
      {/if}
    </div>
  </aside>
{/snippet}

{#if openRuns.length === 0}
  <!-- EMPTY STATE -->
  <div class="flex-1 min-h-0 flex overflow-hidden bg-background">
    <main class="flex-1 min-w-0 overflow-y-auto">
      <div class="max-w-4xl mx-auto px-8 py-10 flex flex-col gap-8">
        <!-- Header -->
        <div class="flex items-end justify-between gap-4 border-b border-border pb-6">
          <div>
            <div class="text-[11px] font-semibold uppercase tracking-[0.08em] text-muted-foreground">
              Mission Control
            </div>
            <h1 class="mt-1.5 text-[24px] font-semibold tracking-tight text-foreground">
              No active missions
            </h1>
          </div>
          <div class="flex items-center gap-2 shrink-0">
            <Button
              variant={emptyPhotoOpen ? "secondary" : "outline"}
              size="default"
              onclick={() => {
                emptyPhotoOpen = !emptyPhotoOpen;
                if (emptyPhotoOpen) void mcStore.refreshPhotos(mcStore.photosScope);
              }}
              title="Browse staged and archived photo_ops"
            >
              <Image class="h-4 w-4" />
              <span>Photo Ops</span>
              {#if mcStore.photos.length > 0}
                <span class="tabular-mono text-[11px] text-muted-foreground">({mcStore.photos.length})</span>
              {/if}
            </Button>
            <Button
              variant={capcomStore.mcPaneMode === "capcom" || capcomStore.mcPaneMode === "split" ? "secondary" : "outline"}
              size="default"
              onclick={() =>
                capcomStore.setMcPaneMode(
                  capcomStore.mcPaneMode === "capcom" || capcomStore.mcPaneMode === "split" ? "logs" : "split",
                )}
              title="Toggle embedded CapCom terminal (Ctrl+`)"
            >
              <Terminal class="h-4 w-4" />
              <span>CapCom</span>
            </Button>
            <Button
              variant="outline"
              size="default"
              onclick={() => mcStore.refreshMissions()}
              disabled={mcStore.missionsLoading}
              title="Rescan missions/"
            >
              <RefreshCw class="h-4 w-4 {mcStore.missionsLoading ? 'animate-spin' : ''}" />
              <span>Refresh</span>
            </Button>
            {@render newRunDropdown("default")}
          </div>
        </div>

        <!-- Compact Monochrome Career & Contracts Strip -->
        <section aria-label="Career and contracts" class="rounded-md border border-border bg-card overflow-hidden">
          <div class="px-4 py-3 border-b border-[color:var(--border-subtle)] flex items-center justify-between gap-4">
            <span class="text-[11px] font-semibold uppercase tracking-[0.07em] text-muted-foreground">
              Career &amp; Contracts
            </span>
            <Badge variant={career.source === "live" ? "go" : "muted"} class="tabular-mono uppercase">
              {career.source === "live" ? "Live kRPC" : career.source === "save" ? "persistent.sfs" : "Unavailable"}
            </Badge>
          </div>

          <div class="grid grid-cols-2 sm:grid-cols-5 divide-y sm:divide-y-0 sm:divide-x divide-[color:var(--border-subtle)] border-b border-[color:var(--border-subtle)] bg-background/50">
            <div class="px-4 py-3">
              <div class="text-[10.5px] uppercase tracking-[0.06em] text-muted-foreground font-semibold">Funds</div>
              <div class="mt-1 tabular-mono text-[14.5px] font-semibold text-foreground">
                {formatFunds(career.funds)}
              </div>
            </div>
            <div class="px-4 py-3">
              <div class="text-[10.5px] uppercase tracking-[0.06em] text-muted-foreground font-semibold">Science</div>
              <div class="mt-1 tabular-mono text-[14.5px] font-semibold text-foreground">
                {career.science.toFixed(1)}
              </div>
            </div>
            <div class="px-4 py-3">
              <div class="text-[10.5px] uppercase tracking-[0.06em] text-muted-foreground font-semibold">Reputation</div>
              <div class="mt-1 tabular-mono text-[14.5px] font-semibold text-foreground">
                {career.reputation.toFixed(1)}
              </div>
            </div>
            <div class="px-4 py-3">
              <div class="text-[10.5px] uppercase tracking-[0.06em] text-muted-foreground font-semibold">Crew</div>
              <div class="mt-1 tabular-mono text-[14.5px] font-semibold text-foreground">
                {career.crew_available} <span class="text-[11.5px] font-normal text-muted-foreground">avail</span>
                <span class="text-zinc-600 mx-1">/</span>
                {career.crew_assigned} <span class="text-[11.5px] font-normal text-muted-foreground">flight</span>
              </div>
            </div>
            <div class="px-4 py-3">
              <div class="text-[10.5px] uppercase tracking-[0.06em] text-muted-foreground font-semibold">Vessels</div>
              <div class="mt-1 tabular-mono text-[14.5px] font-semibold text-foreground">
                {career.vessels_count}
              </div>
            </div>
          </div>

          <div class="px-4 py-3">
            {#if career.active_contracts.length === 0}
              <div class="text-[12.5px] text-muted-foreground">No active contracts loaded.</div>
            {:else}
              <div class="flex flex-col gap-2.5">
                {#each career.active_contracts as c (c.title)}
                  {@const doneCount = c.parameters.filter((p) => p.completed).length}
                  <div class="flex flex-col gap-1">
                    <div class="flex items-center justify-between gap-3">
                      <span class="text-[13px] font-medium text-foreground truncate">{c.title}</span>
                      {#if c.parameters.length > 0}
                        <span class="tabular-mono text-[11.5px] text-muted-foreground shrink-0">
                          {doneCount}/{c.parameters.length}
                        </span>
                      {/if}
                    </div>
                    {#if c.parameters.length > 0}
                      <div class="flex flex-wrap gap-x-3 gap-y-1">
                        {#each c.parameters as param (param.title)}
                          <span
                            class="inline-flex items-center gap-1 text-[11.5px] {param.completed
                              ? 'text-zinc-500 line-through'
                              : 'text-muted-foreground'}"
                          >
                            {#if param.completed}
                              <Check class="h-3 w-3 text-[var(--status-go)] shrink-0" />
                            {:else}
                              <Circle class="h-2.5 w-2.5 text-zinc-600 shrink-0" />
                            {/if}
                            <span>{param.title}</span>
                          </span>
                        {/each}
                      </div>
                    {/if}
                  </div>
                {/each}
              </div>
            {/if}
          </div>
        </section>
      </div>
    </main>

    {#if emptyPhotoOpen}
      <section
        aria-label="Photo Ops gallery"
        class="w-[46%] min-w-[360px] max-w-[680px] shrink-0 border-l border-border flex flex-col min-h-0 overflow-hidden bg-background"
      >
        <PhotoOpsPanel />
      </section>
    {/if}

    {#if capcomStore.mcPaneMode === "capcom" || capcomStore.mcPaneMode === "split"}
      <section
        aria-label="CapCom terminal workspace"
        class="w-[50%] min-w-[380px] max-w-[760px] shrink-0 border-l border-border flex flex-col min-h-0 overflow-hidden bg-background"
      >
        <CapComPanel onclose={() => capcomStore.setMcPaneMode("logs")} />
      </section>
    {/if}

    {#if vessel !== null}
      {@render telemetryRail(null)}
    {/if}

    {#if mcStore.broadcastMode}
      <div class="fixed inset-0 z-40 bg-[#09090b]">
        <LiveViewport3D
          runStatus={null}
          broadcastMode={true}
          resetTrigger={viewportResetTrigger}
        />
      </div>
    {/if}
  </div>
{:else if activeRun}
  <!-- ACTIVE MULTI-TAB MISSION CONTROL -->
  <div class="flex-1 min-h-0 flex flex-col overflow-hidden bg-background">
    <!-- Run Tab Strip (46px) -->
    <div
      class="h-[46px] shrink-0 border-b border-border bg-card px-4 flex items-center justify-between gap-3"
      role="region"
      aria-label="Mission run tabs"
    >
      <div class="flex items-center gap-1.5 min-w-0 overflow-x-auto py-1" role="tablist">
        {#each openRuns as run (run.run_id)}
          {@const selected = run.run_id === activeRun.run_id}
          <div
            role="tab"
            tabindex="0"
            aria-selected={selected}
            onclick={() => mcStore.selectRun(run.run_id)}
            onkeydown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                mcStore.selectRun(run.run_id);
              }
            }}
            class="group inline-flex items-center gap-2 h-8 pl-2.5 pr-1.5 rounded-sm border text-[12.5px] whitespace-nowrap cursor-pointer select-none transition-colors {selected
              ? 'bg-background border-border text-foreground'
              : 'bg-transparent border-transparent text-muted-foreground hover:bg-secondary hover:text-foreground'}"
          >
            <span class="h-2 w-2 rounded-full shrink-0 {statusDotClass(run.status)}"></span>
            <span class="font-medium" title={run.script_path}>{runDisplayName(run)}</span>
            <Badge variant={statusBadgeVariant(run.status)} class="text-[10px] px-1.5 py-0 h-[18px]">
              {run.status}
            </Badge>
            <button
              type="button"
              class="ml-0.5 inline-flex items-center justify-center h-5 w-5 rounded-xs text-muted-foreground hover:text-foreground hover:bg-accent transition-colors cursor-pointer"
              title={isActiveStatus(run.status) ? "Stop & close active run" : "Close run tab"}
              aria-label="Close {runDisplayName(run)} tab"
              onclick={(e) => handleTabCloseClick(e, run)}
            >
              <X class="h-3 w-3" />
            </button>
          </div>
        {/each}
      </div>

      <div class="flex items-center gap-2.5 shrink-0">
        <!-- Segmented Center View Switcher -->
        <div
          class="inline-flex items-center rounded-md border border-border bg-background p-0.5"
          role="group"
          aria-label="Center stage layout"
        >
          {#each [
            { id: "logs", label: "Logs" },
            { id: "split", label: "Split" },
            { id: "3d", label: "Live 3D" },
          ] as mode (mode.id)}
            <button
              type="button"
              onclick={() => (centerMode = mode.id as CenterMode)}
              class="h-7 px-2.5 rounded-sm text-[12px] font-medium transition-colors cursor-pointer {centerMode === mode.id
                ? 'bg-secondary text-foreground'
                : 'text-muted-foreground hover:text-foreground'}"
              aria-pressed={centerMode === mode.id}
            >
              {mode.label}
            </button>
          {/each}
        </div>

        {@render newRunDropdown("sm")}
      </div>
    </div>

    <!-- Inline Active-Tab Close Confirmation Bar -->
    {#if confirmingRun}
      <div
        class="shrink-0 px-4 py-2 border-b border-[color:var(--status-warn-border)] bg-[color:var(--status-warn-bg)] flex items-center justify-between gap-4 text-[12.5px]"
        role="alert"
      >
        <div class="flex items-center gap-2 text-amber-100 min-w-0">
          <AlertTriangle class="h-4 w-4 text-[var(--status-warn)] shrink-0" />
          <span class="truncate">
            Stop &amp; close active run
            <strong class="font-semibold text-amber-50">{runDisplayName(confirmingRun)}</strong>
            ({confirmingRun.status})? This will terminate the script process and disarm autopilots.
          </span>
        </div>
        <div class="flex items-center gap-2 shrink-0">
          <Button
            variant="outline"
            size="sm"
            class="h-7 text-[12px]"
            onclick={() => (confirmCloseRunId = null)}
          >
            Cancel
          </Button>
          <Button
            variant="destructive"
            size="sm"
            class="h-7 text-[12px]"
            onclick={() => confirmForceClose(confirmingRun.run_id)}
          >
            Stop &amp; Close
          </Button>
        </div>
      </div>
    {/if}

    <!-- 3-Column Flight Console (250px | 1fr | 328px when vessel active) -->
    <div
      class="flex-1 min-h-0 grid {vessel !== null
        ? 'grid-cols-[250px_minmax(0,1fr)_328px]'
        : 'grid-cols-[250px_minmax(0,1fr)]'}"
    >
      <!-- LEFT RAIL: AST Steps Timeline + Metadata -->
      <aside
        class="border-r border-border bg-card flex flex-col min-h-0"
        aria-label="Mission steps"
      >
        <div class="px-4 py-3 border-b border-[color:var(--border-subtle)] flex items-center justify-between gap-2 shrink-0">
          <span class="text-[11px] font-semibold uppercase tracking-[0.07em] text-muted-foreground">
            Mission Steps
          </span>
          <span class="tabular-mono text-[11.5px] text-muted-foreground">
            {stepProgressLabel(activeRun)}
          </span>
        </div>

        <div class="flex-1 min-h-0 overflow-y-auto p-2.5 flex flex-col gap-1">
          {#if activeRun.steps.length === 0}
            <div class="px-2.5 py-4 text-[12px] text-muted-foreground">
              No AST mission steps detected in <span class="font-medium text-foreground">{runDisplayName(activeRun)}</span>.
            </div>
          {:else}
            {#each activeRun.steps as step, idx (step)}
              {@const st = stepState(activeRun, step)}
              {@const isSelected = selectedStep === step}
              <button
                type="button"
                onclick={() => (selectedStep = isSelected ? null : step)}
                class="w-full flex items-start gap-2.5 px-2.5 py-2 rounded-sm border text-left transition-colors cursor-pointer {isSelected
                  ? 'bg-secondary border-border'
                  : st === 'running' || st === 'handover' || st === 'manual'
                    ? 'bg-zinc-900/80 border-border'
                    : 'bg-transparent border-transparent hover:bg-secondary/60'}"
              >
                <span class="mt-0.5 shrink-0">
                  {#if st === "done"}
                    <CheckCircle2 class="h-4 w-4 text-zinc-400" />
                  {:else if st === "running"}
                    <Loader2 class="h-4 w-4 text-[var(--status-go)] animate-spin" />
                  {:else if st === "handover" || st === "manual"}
                    <PauseCircle class="h-4 w-4 text-[var(--status-warn)]" />
                  {:else if st === "aborted"}
                    <XCircle class="h-4 w-4 text-[var(--status-danger)]" />
                  {:else}
                    <Circle class="h-4 w-4 text-zinc-700" />
                  {/if}
                </span>
                <div class="min-w-0 flex-1">
                  <div
                    class="tabular-mono text-[12px] font-medium leading-snug break-words {st === 'pending'
                      ? 'text-muted-foreground'
                      : 'text-foreground'}"
                  >
                    {step}
                  </div>
                  <div class="mt-0.5 flex items-center justify-between text-[11px] text-muted-foreground">
                    <span class="tabular-mono">#{idx + 1}</span>
                    <span class="uppercase tracking-wider text-[10px]">
                      {st === "running"
                        ? "active"
                        : st === "handover"
                          ? "handover"
                          : st === "manual"
                            ? "manual"
                            : st === "aborted"
                              ? "stopped"
                              : st === "done"
                                ? "done"
                                : "pending"}
                    </span>
                  </div>
                </div>
              </button>
            {/each}
          {/if}
        </div>

        <!-- Quick Step Resume Action Bar -->
        {#if selectedStep}
          <div class="mx-2.5 mb-2.5 p-2.5 rounded-sm border border-border bg-background flex flex-col gap-2 shrink-0">
            <div class="flex items-center justify-between gap-2">
              <span class="tabular-mono text-[11.5px] font-medium text-foreground truncate" title={selectedStep}>
                {selectedStep}
              </span>
              <button
                type="button"
                class="text-[11px] text-muted-foreground hover:text-foreground cursor-pointer"
                onclick={() => (selectedStep = null)}
              >
                Close
              </button>
            </div>
            {#if activeRun.status === "MANUAL"}
              <Button
                variant="warn"
                size="sm"
                class="w-full h-7 text-[12px]"
                disabled={actionBusy}
                onclick={() => handleGiveBack(selectedStep)}
              >
                <Play class="h-3 w-3" />
                <span>Give Back --from step</span>
              </Button>
            {:else}
              <Button
                variant="secondary"
                size="sm"
                class="w-full h-7 text-[12px]"
                onclick={() => openNewRunModal(activeRun.script_path || activeRun.script, selectedStep, false)}
              >
                <RotateCcw class="h-3 w-3" />
                <span>Resume --from {selectedStep}</span>
              </Button>
            {/if}
          </div>
        {/if}

        <!-- Bottom Metadata Block -->
        <div class="shrink-0 border-t border-border bg-background px-4 py-3 flex flex-col gap-1.5 text-[11.5px]">
          <div class="flex items-center justify-between gap-2">
            <span class="text-muted-foreground">PID</span>
            <span class="tabular-mono text-foreground">{activeRun.pid ?? "—"}</span>
          </div>
          <div class="flex items-center justify-between gap-2">
            <span class="text-muted-foreground">Elapsed</span>
            <span class="tabular-mono text-foreground">
              {formatElapsed(activeRun.started_at, activeRun.ended_at, nowSec)}
            </span>
          </div>
          <div class="flex items-center justify-between gap-2">
            <span class="text-muted-foreground">Flags</span>
            <span class="tabular-mono text-foreground truncate text-right" title={activeRun.flags.join(" ")}>
              {activeRun.flags.length > 0 ? activeRun.flags.join(" ") : "(default)"}
            </span>
          </div>
          {#if activeRun.log_path}
            <div
              class="mt-1 rounded-xs border border-[color:var(--border-subtle)] bg-card px-2 py-1.5 tabular-mono text-[10.5px] text-muted-foreground break-all leading-snug"
              title={activeRun.log_path}
            >
              {activeRun.log_path}
            </div>
          {/if}
          {#if vessel === null && isActiveStatus(activeRun.status)}
            <div class="mt-2 pt-2 border-t border-[color:var(--border-subtle)] flex flex-col gap-1.5">
              {#if activeRun.status === "MANUAL"}
                <Button
                  variant="warn"
                  size="sm"
                  class="w-full h-7 text-[12px]"
                  disabled={actionBusy}
                  onclick={() => handleGiveBack(selectedStep)}
                >
                  <Play class="h-3 w-3" />
                  <span>{selectedStep ? `Give Back (--from ${selectedStep})` : "Give Back"}</span>
                </Button>
              {:else if activeRun.status === "RUNNING" || activeRun.status === "HANDOVER"}
                <Button
                  variant="secondary"
                  size="sm"
                  class="w-full h-7 text-[12px]"
                  disabled={actionBusy}
                  onclick={handleTakeControl}
                >
                  <Hand class="h-3 w-3" />
                  <span>Take Control</span>
                </Button>
              {/if}
              <Button
                variant="destructive"
                size="sm"
                class="w-full h-7 text-[12px]"
                disabled={actionBusy}
                onclick={handleAbort}
              >
                <ShieldAlert class="h-3 w-3" />
                <span>Abort &amp; Safe</span>
              </Button>
            </div>
          {/if}
        </div>
      </aside>

      <!-- CENTER STAGE: Handover Banner + Live 3D + Log Stream -->
      <section class="flex flex-col min-w-0 min-h-0 bg-background" aria-label="Live mission console">
        <!-- Pinned Amber Handover Banner -->
        {#if activeRun.status === "HANDOVER"}
          <div
            class="shrink-0 px-5 py-3 border-b border-[color:var(--status-warn-border)] bg-[color:var(--status-warn-bg)] flex flex-wrap items-center justify-between gap-3"
            role="alert"
          >
            <div class="flex items-start gap-3 min-w-0 flex-1">
              <Badge variant="warn" class="mt-0.5 shrink-0">
                <span class="h-1.5 w-1.5 rounded-full bg-[var(--status-warn)]"></span>
                HANDOVER
              </Badge>
              <div class="min-w-0">
                <div class="text-[12px] font-semibold text-amber-200">
                  Operator confirmation required · wait_for_player()
                </div>
                <div class="mt-0.5 text-[13.5px] text-foreground leading-snug">
                  {activeRun.handover_prompt || "Press Continue (Enter) when ready to proceed."}
                </div>
              </div>
            </div>
            <div class="flex items-center gap-2 shrink-0 flex-wrap">
              {#if handoverNextScript}
                {@const nextLabel = formatScriptLabel(handoverNextScript)}
                {#if existingNextRun}
                  <Button
                    variant="outline"
                    size="sm"
                    class="shrink-0 border-[color:var(--status-warn-border)] bg-background/60 text-amber-100 hover:bg-amber-500/20 hover:text-amber-50"
                    title={handoverNextScript}
                    onclick={() => mcStore.selectRun(existingNextRun.run_id)}
                  >
                    <ArrowRight class="h-3.5 w-3.5 shrink-0" />
                    <span>Switch to <span class="tabular-mono">{nextLabel}</span></span>
                  </Button>
                {:else}
                  <Button
                    variant="outline"
                    size="sm"
                    class="shrink-0 border-[color:var(--status-warn-border)] bg-background/60 text-amber-100 hover:bg-amber-500/20 hover:text-amber-50"
                    title={handoverNextScript}
                    disabled={actionBusy || Boolean(launchingScript)}
                    onclick={() => handleQuickLaunch(handoverNextScript)}
                  >
                    {#if launchingScript === handoverNextScript}
                      <Loader2 class="h-3.5 w-3.5 shrink-0 animate-spin" />
                    {:else}
                      <Play class="h-3.5 w-3.5 shrink-0" />
                    {/if}
                    <span>Launch <span class="tabular-mono">{nextLabel}</span> in New Tab</span>
                  </Button>
                {/if}
              {/if}
              <Button
                variant="warn"
                size="sm"
                class="shrink-0"
                disabled={actionBusy}
                onclick={handleContinue}
              >
                <span>Continue</span>
                <kbd class="ml-1 px-1.5 py-0.5 rounded-xs bg-black/20 border border-black/30 tabular-mono text-[11px] leading-none">
                  Enter
                </kbd>
              </Button>
            </div>
          </div>
        {/if}

        <div class="flex-1 min-h-0 flex flex-col">
          <!-- Persistent Live 3D Viewport (stays mounted in-place across Standard Cockpit <-> Broadcast Mode) -->
          <div
            class={mcStore.broadcastMode
              ? "fixed inset-0 z-40 bg-[#09090b]"
              : centerMode === "split"
                ? "flex-[0_0_45%] min-h-[240px] border-b border-border flex flex-col bg-background"
                : centerMode === "3d"
                  ? "flex-1 min-h-0 flex flex-col bg-background"
                  : "hidden"}
          >
            <LiveViewport3D
              runStatus={activeRun?.status ?? null}
              broadcastMode={mcStore.broadcastMode}
              resetTrigger={viewportResetTrigger}
            />
          </div>

          <!-- Console Workspace: Logs | CapCom | Logs + CapCom | Photo Ops -->
          {#if centerMode === "logs" || centerMode === "split"}
            <div class="flex-1 min-h-0 flex overflow-hidden bg-background">
              {#if capcomStore.mcPaneMode === "photos"}
                <PhotoOpsPanel leftSlot={consolePaneToggle} />
              {:else}
                {#if capcomStore.mcPaneMode === "logs" || capcomStore.mcPaneMode === "split"}
                {@const isSplitPane = capcomStore.mcPaneMode === "split"}
                <div
                  class="flex-1 min-w-0 min-h-0 flex flex-col bg-background {isSplitPane
                    ? 'border-r border-border'
                    : ''}"
                >
                  <!-- Log Toolbar -->
                  <div
                    class="h-11 shrink-0 px-3 border-b border-[color:var(--border-subtle)] bg-card flex items-center justify-between gap-2 overflow-x-auto"
                  >
                    <div class="flex items-center gap-2.5 min-w-0 shrink-0">
                      {@render consolePaneToggle()}
                      {#if !isSplitPane}
                        <span class="tabular-mono text-[11.5px] text-muted-foreground whitespace-nowrap">
                          {filteredLogs.length}{#if filteredLogs.length !== activeLogs.length} / {activeLogs.length}{/if} lines
                        </span>
                      {/if}
                    </div>

                    <div class="flex items-center gap-1.5 shrink-0">
                      <div class="relative">
                        <Search class="h-3.5 w-3.5 text-muted-foreground absolute left-2 top-1/2 -translate-y-1/2 pointer-events-none" />
                        <input
                          type="search"
                          bind:value={logSearch}
                          placeholder={isSplitPane ? "Filter..." : "Filter logs..."}
                          aria-label="Filter log lines"
                          class="h-7 rounded-sm border border-input bg-background pl-7 pr-2 text-[12px] text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-ring {isSplitPane
                            ? 'w-24 xl:w-32'
                            : 'w-44'}"
                        />
                      </div>

                      <div
                        class="inline-flex items-center rounded-sm border border-border bg-background p-0.5"
                        role="group"
                        aria-label="Log verbosity"
                      >
                        <button
                          type="button"
                          onclick={() => (logVerbosity = "EVENTS")}
                          title="Show only SAFE, PROMPT, WARN, ERROR, ABORT, and step headers"
                          class="h-6 px-1.5 rounded-xs text-[11px] font-medium cursor-pointer transition-colors {logVerbosity === 'EVENTS'
                            ? 'bg-secondary text-foreground'
                            : 'text-muted-foreground hover:text-foreground'}"
                        >
                          EVENTS
                        </button>
                        <button
                          type="button"
                          onclick={() => (logVerbosity = "INFO")}
                          class="h-6 px-1.5 rounded-xs text-[11px] font-medium cursor-pointer transition-colors {logVerbosity === 'INFO'
                            ? 'bg-secondary text-foreground'
                            : 'text-muted-foreground hover:text-foreground'}"
                        >
                          INFO
                        </button>
                        <button
                          type="button"
                          onclick={() => (logVerbosity = "DEBUG")}
                          class="h-6 px-1.5 rounded-xs text-[11px] font-medium cursor-pointer transition-colors {logVerbosity === 'DEBUG'
                            ? 'bg-secondary text-foreground'
                            : 'text-muted-foreground hover:text-foreground'}"
                        >
                          DEBUG
                        </button>
                      </div>

                      <button
                        type="button"
                        onclick={() => (autoScroll = !autoScroll)}
                        aria-pressed={autoScroll}
                        title="Toggle automatic log scroll"
                        class="h-7 px-2 rounded-sm border text-[11px] font-medium transition-colors cursor-pointer whitespace-nowrap {autoScroll
                          ? 'border-zinc-600 bg-secondary text-foreground'
                          : 'border-border bg-transparent text-muted-foreground hover:text-foreground'}"
                      >
                        {isSplitPane ? "Auto" : "Auto-scroll"}
                      </button>

                      <Button
                        variant="outline"
                        size="sm"
                        class="h-7 {isSplitPane ? 'px-2' : 'px-2.5'} text-[11.5px]"
                        disabled={!activeRun.log_path}
                        onclick={() => copyLogPath(activeRun.log_path)}
                        title="Copy per-run log file path"
                      >
                        <Copy class="h-3 w-3" />
                        {#if !isSplitPane}
                          <span>Copy path</span>
                        {/if}
                      </Button>
                    </div>
                  </div>

                  <!-- Log Lines -->
                  <div
                    bind:this={logScrollEl}
                    onscroll={handleLogScroll}
                    class="flex-1 min-h-0 overflow-y-auto px-4 py-2.5 tabular-mono text-[12px] leading-[1.65]"
                    role="log"
                    aria-live="polite"
                  >
                    {#if filteredLogs.length === 0}
                      <div class="py-10 text-center font-sans text-[13px] text-muted-foreground">
                        {activeLogs.length === 0
                          ? "Waiting for log output..."
                          : "No log lines match the current filter."}
                      </div>
                    {:else}
                      {#each filteredLogs as entry (entry.seq)}
                        {@const stepRow = isStepLogLine(entry)}
                        <div
                          class="grid grid-cols-[72px_62px_minmax(0,1fr)] gap-2.5 px-1.5 py-0.5 rounded-xs hover:bg-white/[0.03] items-baseline {stepRow
                            ? 'mt-1.5 pt-1.5 border-t border-[color:var(--border-subtle)]'
                            : ''}"
                        >
                          <span class="text-zinc-500 select-none truncate">{entry.ts}</span>
                          <span
                            class="inline-flex items-center justify-center rounded-xs px-1 py-0 text-[10px] leading-[17px] font-semibold tracking-wide select-none {logBadgeClass(
                              entry.level,
                              stepRow,
                            )}"
                          >
                            {entry.level}
                          </span>
                          <span
                            class="whitespace-pre-wrap break-words {logMessageClass(
                              entry.level,
                              stepRow,
                            )}"
                          >
                            {entry.message}
                          </span>
                        </div>
                      {/each}
                    {/if}
                  </div>
                </div>
              {/if}

              {#if capcomStore.mcPaneMode === "capcom" || capcomStore.mcPaneMode === "split"}
                <div class="flex-1 min-w-0 min-h-0 flex flex-col">
                  <CapComPanel
                    leftSlot={capcomStore.mcPaneMode === "capcom" ? consolePaneToggle : undefined}
                    compact={capcomStore.mcPaneMode === "split"}
                  />
                </div>
              {/if}
              {/if}
            </div>
          {/if}
        </div>
      </section>

      <!-- RIGHT RAIL: Active Vessel Telemetry & Safety Footer -->
      {#if vessel !== null}
        {@render telemetryRail(activeRun)}
      {/if}
    </div>
  </div>
{/if}

{#if mcStore.broadcastMode}
  <BroadcastOverlay
    {activeRun}
    onResetCamera={() => (viewportResetTrigger += 1)}
    onContinueHandover={handleContinue}
    {actionBusy}
  />
{/if}

<NewRunModal
  open={modalOpen}
  initialScript={modalInitialScript}
  initialFromStep={modalInitialFromStep}
  initialShowReport={modalInitialShowReport}
  onclose={() => (modalOpen = false)}
/>
