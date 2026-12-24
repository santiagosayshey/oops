<script lang="ts">
  import { mcStore } from "$lib/stores/mc.svelte";
  import type { Effective3DViewMode, Live3DViewMode, ResourceLevel, RunInfo } from "$lib/types/mc";
  import {
    Archive,
    Camera,
    Eye,
    EyeOff,
    Image,
    Loader2,
    Minimize2,
    RotateCcw,
    X,
  } from "lucide-svelte";

  interface Props {
    activeRun: RunInfo | null;
    onResetCamera: () => void;
    onContinueHandover?: () => void;
    actionBusy?: boolean;
  }

  let { activeRun, onResetCamera, onContinueHandover, actionBusy = false }: Props = $props();

  let velUnit = $state<"ms" | "kmh">("ms");
  let minimalHud = $state<boolean>(false);
  let photoDrawerOpen = $state<boolean>(false);

  // Transient AUTO-CUT callout banner when effective mode shifts in Auto mode
  let cutBannerText = $state<string>("");
  let cutBannerVisible = $state<boolean>(false);
  let lastSeenEffective: Effective3DViewMode | null = null;
  let cutTimer: ReturnType<typeof setTimeout> | null = null;

  $effect(() => {
    const eff = mcStore.effective3dViewMode;
    if (lastSeenEffective !== null && eff !== lastSeenEffective && mcStore.live3dViewMode === "auto") {
      cutBannerText = `AUTO-CUT · ${eff.toUpperCase()} 3D VIEW`;
      cutBannerVisible = true;
      if (cutTimer) clearTimeout(cutTimer);
      cutTimer = setTimeout(() => {
        cutBannerVisible = false;
      }, 2200);
    }
    lastSeenEffective = eff;
    return () => {
      if (cutTimer) clearTimeout(cutTimer);
    };
  });

  const telemetry = $derived(mcStore.displayTelemetry);
  const vessel = $derived(telemetry.vessel);
  const guidance = $derived(telemetry.guidance ?? null);
  const effectiveMode = $derived(mcStore.effective3dViewMode);
  const viewMode = $derived(mcStore.live3dViewMode);
  const gLoad = $derived(mcStore.liveGLoad);
  const canCapture = $derived(telemetry.connected && telemetry.scene === "flight");

  const effectiveModeLabel = $derived(
    effectiveMode === "ground" ? "Ground" : effectiveMode === "orbital" ? "Orbital" : "Transfer",
  );

  // Velocity gauge (surface speed in Ground, orbital speed in Orbital/Transfer)
  const rawSpeedMs = $derived.by(() => {
    if (!vessel) return 0;
    return effectiveMode === "ground" ? vessel.surf_speed_ms : vessel.orb_speed_ms;
  });

  const displaySpeedVal = $derived.by(() => {
    const val = velUnit === "kmh" ? rawSpeedMs * 3.6 : rawSpeedMs;
    if (!Number.isFinite(val)) return "0";
    return val >= 100 ? Math.round(val).toLocaleString() : val.toFixed(1);
  });

  // Arc length for M 18 98 A 60 60 0 1 1 132 98 is ~254
  const ARC_LEN = 254;
  const velArcOffset = $derived.by(() => {
    const maxRef = effectiveMode === "transfer" ? 4000 : 2500;
    const frac = Math.max(0, Math.min(1, rawSpeedMs / maxRef));
    return ARC_LEN * (1 - frac);
  });

  const altMeters = $derived(vessel ? (effectiveMode === "ground" ? vessel.alt_agl_m : vessel.alt_asl_m) : 0);
  const altDisplay = $derived.by(() => {
    const abs = Math.abs(altMeters);
    if (abs >= 1_000_000) return { val: (altMeters / 1_000_000).toFixed(2), unit: "Mm" };
    if (abs >= 10_000) return { val: (altMeters / 1000).toFixed(1), unit: "km" };
    if (abs >= 1000) return { val: (altMeters / 1000).toFixed(2), unit: "km" };
    return { val: Math.round(altMeters).toLocaleString(), unit: "m" };
  });

  // Log-scaled altitude arc (0 m -> 10 km -> 100 km -> 10 Mm) so ascent & orbit both read crisply
  const altArcOffset = $derived.by(() => {
    const km = Math.max(0, altMeters / 1000);
    const frac = Math.max(0, Math.min(1, Math.log10(1 + km) / Math.log10(1 + 500)));
    return ARC_LEN * (1 - frac);
  });

  // Primary stage propellant bar (prefers LiquidFuel / LqdMethane / LqdHydrogen / MonoPropellant)
  const primaryProp = $derived.by<{ label: string; pct: number }>(() => {
    const resList: ResourceLevel[] = vessel?.resources ?? [];
    const prefOrder = ["LiquidFuel", "LqdMethane", "LqdHydrogen", "MonoPropellant", "ElectricCharge"];
    for (const key of prefOrder) {
      const found = resList.find((r) => r.name === key && r.max_amount > 0);
      if (found) {
        return {
          label: `${found.label || found.name} Prop`,
          pct: Math.max(0, Math.min(100, (found.amount / found.max_amount) * 100)),
        };
      }
    }
    return { label: "Stage Prop", pct: 0 };
  });

  const throttlePct = $derived(Math.round(Math.max(0, Math.min(1, vessel?.throttle ?? 0)) * 100));
  const gLoadPct = $derived(Math.max(0, Math.min(100, (gLoad / 6.0) * 100)));

  // Large bottom-center T+ / T- Mission Clock
  const clockParts = $derived.by(() => {
    if (!vessel) return { sign: "T-", digits: "00:00:00" };
    const sit = (vessel.situation || "").toLowerCase();
    const met = Number.isFinite(vessel.met_s) ? vessel.met_s : 0;
    if (sit === "pre_launch" && met < 0.5) {
      return { sign: "T-", digits: "00:00:00" };
    }
    const total = Math.max(0, Math.floor(met));
    const days = Math.floor(total / 86400);
    const hrs = Math.floor((total % 86400) / 3600);
    const mins = Math.floor((total % 3600) / 60);
    const secs = total % 60;
    const hms = `${String(hrs).padStart(2, "0")}:${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
    return { sign: "T+", digits: days > 0 ? `${days}d ${hms}` : hms };
  });

  // Phase / Milestone Callout
  const phaseCallout = $derived.by(() => {
    if (activeRun?.status === "HANDOVER") return "OPERATOR HANDOVER · AWAITING CONTINUE";
    if (guidance?.phase) return guidance.phase.toUpperCase();
    if (activeRun?.current_step) return activeRun.current_step.replaceAll("_", " ").toUpperCase();
    if (!vessel) return telemetry.connected ? `SCENE · ${telemetry.scene.toUpperCase()}` : "STANDBY · KSP OFFLINE";
    const sit = (vessel.situation || "").toLowerCase();
    if (sit === "pre_launch") return `PAD STANDBY · ${vessel.body.toUpperCase()}`;
    if (sit === "landed" || sit === "splashed") return `${sit.toUpperCase()} · ${vessel.body.toUpperCase()}`;
    if (effectiveMode === "transfer") return `TRANSFER TRAJECTORY · ${vessel.body.toUpperCase()}`;
    if (effectiveMode === "orbital") return `ORBITAL FLIGHT · ${vessel.body.toUpperCase()}`;
    return vessel.throttle > 0.02
      ? `POWERED ASCENT · ${vessel.body.toUpperCase()}`
      : `ATMOSPHERIC FLIGHT · ${vessel.body.toUpperCase()}`;
  });

  // Milestone strip: live AST mission steps (windowed to max 7) or generic flight milestones
  interface MilestoneChip {
    label: string;
    state: "passed" | "active" | "pending";
  }
  const milestones = $derived.by<MilestoneChip[]>(() => {
    if (activeRun && activeRun.steps.length > 0) {
      const steps = activeRun.steps;
      const curIdx = activeRun.current_step ? steps.indexOf(activeRun.current_step) : -1;
      let start = 0;
      const maxShow = 7;
      if (steps.length > maxShow) {
        const focus = curIdx >= 0 ? curIdx : 0;
        start = Math.max(0, Math.min(steps.length - maxShow, focus - 3));
      }
      const slice = steps.slice(start, start + maxShow);
      return slice.map((step) => {
        const isCur = activeRun.current_step === step && activeRun.status !== "DONE";
        const isDone = activeRun.steps_seen.includes(step) && !isCur;
        const short = step.replaceAll("_", " ").slice(0, 14);
        return {
          label: short,
          state: isCur ? "active" : isDone ? "passed" : "pending",
        };
      });
    }

    // Free-flight milestones
    const sit = (vessel?.situation || "").toLowerCase();
    const altKm = (vessel?.alt_asl_m ?? 0) / 1000;
    const stageIdx = !vessel
      ? -1
      : effectiveMode === "transfer"
        ? 4
        : sit === "orbiting" || sit === "escaping"
          ? 3
          : altKm >= 70
            ? 2
            : sit === "flying" || sit === "sub_orbital"
              ? 1
              : 0;
    const labels = ["Pad", "Ascent", "Vacuum", "Orbit", "Transfer"];
    return labels.map((label, idx) => ({
      label,
      state: idx < stageIdx ? "passed" : idx === stageIdx ? "active" : "pending",
    }));
  });

  function formatAltCompact(m: number): string {
    if (!Number.isFinite(m)) return "—";
    const abs = Math.abs(m);
    if (abs >= 1_000_000) return `${(m / 1_000_000).toFixed(2)} Mm`;
    if (abs >= 10_000) return `${(m / 1000).toFixed(1)} km`;
    if (abs >= 1000) return `${(m / 1000).toFixed(2)} km`;
    return `${Math.round(m)} m`;
  }

  function handleViewSelect(mode: Live3DViewMode) {
    mcStore.setLive3dViewMode(mode);
  }

  function handleBroadcastKeydown(e: KeyboardEvent) {
    const target = e.target as HTMLElement | null;
    if (target) {
      const tag = target.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || target.isContentEditable) {
        return;
      }
    }
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (mcStore.lightboxPhotoId) return;

    const k = e.key.toLowerCase();
    if (k === "h") {
      e.preventDefault();
      minimalHud = !minimalHud;
    } else if (k === "r") {
      e.preventDefault();
      onResetCamera();
    } else if (e.key === "Escape" && photoDrawerOpen) {
      e.preventDefault();
      e.stopPropagation();
      photoDrawerOpen = false;
    }
  }
</script>

<svelte:window onkeydown={handleBroadcastKeydown} />

<!-- Subtle top/bottom edge vignettes so floating HUD stays crisp over 3D canvas -->
<div
  class="pointer-events-none fixed top-0 left-0 right-0 h-[116px] z-[41]"
  style="background: linear-gradient(180deg, rgba(6,6,8,0.82) 0%, rgba(6,6,8,0.3) 56%, transparent 100%);"
></div>
<div
  class="pointer-events-none fixed bottom-0 left-0 right-0 h-[236px] z-[41]"
  style="background: linear-gradient(0deg, rgba(6,6,8,0.92) 0%, rgba(6,6,8,0.56) 54%, transparent 100%);"
></div>

<div class="pointer-events-none fixed inset-0 z-[42] select-none">
  <!-- TOP FRAMING BAR -->
  <div class="absolute top-4 left-4 right-4 flex items-start justify-between gap-3 flex-wrap">
    <!-- Top-Left: Mission Chip + View Switcher + Cadence/Warp -->
    <div class="pointer-events-auto flex items-center gap-2 flex-wrap">
      <div class="flex items-center gap-2.5 h-9 px-3 rounded-md border border-zinc-700/70 bg-zinc-950/80 backdrop-blur-md">
        <span
          class="h-2 w-2 rounded-full shrink-0 {telemetry.connected
            ? activeRun?.status === 'HANDOVER'
              ? 'bg-[var(--status-warn)] shadow-[0_0_8px_rgba(245,158,11,0.75)]'
              : 'bg-[var(--status-go)] shadow-[0_0_8px_rgba(34,197,94,0.75)]'
            : 'bg-zinc-600'}"
        ></span>
        <div class="leading-tight">
          <div class="text-[12px] font-semibold tracking-[0.06em] uppercase text-foreground whitespace-nowrap">
            OOPS · {activeRun ? activeRun.script : vessel ? vessel.name : "BROADCAST"}
          </div>
          <div class="tabular-mono text-[10.5px] text-muted-foreground whitespace-nowrap">
            {#if vessel}
              {vessel.name} · {vessel.body} · {vessel.situation}
            {:else}
              {telemetry.connected ? telemetry.scene : "kRPC offline"}
            {/if}
          </div>
        </div>
      </div>

      <!-- 3D View Switcher: Auto | Ground | Orbital | Transfer -->
      <div
        class="inline-flex items-center h-9 p-[3px] gap-0.5 rounded-md border border-zinc-700/70 bg-zinc-950/80 backdrop-blur-md"
        role="group"
        aria-label="Broadcast 3D view mode"
      >
        <button
          type="button"
          onclick={() => handleViewSelect("auto")}
          class="h-7 px-2.5 rounded-xs text-[11.5px] font-medium transition-colors cursor-pointer whitespace-nowrap {viewMode === 'auto'
            ? 'bg-primary text-primary-foreground font-semibold'
            : 'text-muted-foreground hover:text-foreground hover:bg-white/5'}"
        >
          Auto ({effectiveModeLabel})
        </button>
        {#each [
          { id: "ground", label: "Ground" },
          { id: "orbital", label: "Orbital" },
          { id: "transfer", label: "Transfer" },
        ] as opt (opt.id)}
          <button
            type="button"
            onclick={() => handleViewSelect(opt.id as Live3DViewMode)}
            class="h-7 px-2.5 rounded-xs text-[11.5px] font-medium transition-colors cursor-pointer whitespace-nowrap {viewMode === opt.id
              ? 'bg-primary text-primary-foreground font-semibold'
              : 'text-muted-foreground hover:text-foreground hover:bg-white/5'}"
          >
            {opt.label}
          </button>
        {/each}
      </div>

      {#if !minimalHud}
        <div class="hidden md:inline-flex items-center gap-2 h-9 px-2.5 rounded-md border border-zinc-700/60 bg-zinc-950/75 backdrop-blur-md tabular-mono text-[11px] text-muted-foreground">
          <span class="rounded-xs px-1.5 py-0.5 text-[9.5px] font-semibold uppercase tracking-wider border border-[color:var(--status-go-border)] bg-[color:var(--status-go-bg)] text-emerald-300">
            {mcStore.liveCadenceHz || 20} Hz
          </span>
          <span>{mcStore.liveFps || 60} fps</span>
          <span class="text-zinc-700">·</span>
          <span>{mcStore.trailLength} pts</span>
          {#if telemetry.warp_factor > 1}
            <span class="rounded-xs px-1.5 py-0.5 text-[10px] font-semibold border border-[color:var(--status-warn-border)] bg-[color:var(--status-warn-bg)] text-amber-200">
              {telemetry.warp_factor}×{telemetry.physics_warp ? " PHYS" : ""}
            </span>
          {/if}
        </div>
      {/if}
    </div>

    <!-- Top-Right: [Photo], [photo_ops], HUD Toggle, Reset Cam, Exit Broadcast -->
    <div class="pointer-events-auto flex items-center gap-2 flex-wrap">
      <button
        type="button"
        disabled={!canCapture || mcStore.photoCapturing}
        onclick={() => mcStore.takePhoto({ label: "broadcast", hide_ui: true, scale: 1 })}
        title={canCapture
          ? "Capture HUD-free screenshot (POST /api/photo — staged PNG, zero mid-flight encoding)"
          : "Photo capture requires KSP in Flight scene"}
        class="inline-flex items-center gap-1.5 h-9 px-3 rounded-md border text-[12px] font-medium backdrop-blur-md transition-colors cursor-pointer whitespace-nowrap {canCapture
          ? 'border-zinc-500/70 bg-zinc-900/90 text-foreground hover:border-zinc-300 hover:bg-zinc-800/90'
          : 'border-zinc-800 bg-zinc-950/75 text-muted-foreground opacity-60 cursor-not-allowed'}"
      >
        {#if mcStore.photoCapturing}
          <Loader2 class="h-3.5 w-3.5 animate-spin" />
        {:else}
          <Camera class="h-3.5 w-3.5" />
        {/if}
        <span>Photo</span>
        <span class="inline-flex items-center justify-center min-w-[18px] h-[18px] px-1.5 rounded-full bg-white/15 tabular-mono text-[10.5px]">
          {mcStore.photos.length}
        </span>
      </button>

      {#if !minimalHud}
        <button
          type="button"
          onclick={() => {
            photoDrawerOpen = !photoDrawerOpen;
            if (photoDrawerOpen) void mcStore.refreshPhotos(mcStore.photosScope);
          }}
          class="inline-flex items-center gap-1.5 h-9 px-3 rounded-md border text-[12px] font-medium backdrop-blur-md transition-colors cursor-pointer whitespace-nowrap {photoDrawerOpen
            ? 'border-sky-400/60 bg-sky-500/15 text-sky-200'
            : 'border-zinc-700/70 bg-zinc-950/80 text-foreground hover:border-zinc-500'}"
        >
          <Image class="h-3.5 w-3.5" />
          <span>photo_ops</span>
          {#if mcStore.photosTotalStagedCount > 0}
            <span class="h-1.5 w-1.5 rounded-full bg-[var(--status-warn)]"></span>
          {/if}
        </button>

        <button
          type="button"
          onclick={onResetCamera}
          title="Reset 3D camera (R)"
          class="inline-flex items-center gap-1.5 h-9 px-2.5 rounded-md border border-zinc-700/70 bg-zinc-950/80 text-[12px] font-medium text-muted-foreground hover:text-foreground hover:border-zinc-500 backdrop-blur-md transition-colors cursor-pointer whitespace-nowrap"
        >
          <RotateCcw class="h-3.5 w-3.5" />
          <span>Reset</span>
        </button>
      {/if}

      <button
        type="button"
        onclick={() => (minimalHud = !minimalHud)}
        title="Toggle minimal broadcast HUD (H)"
        class="inline-flex items-center gap-1.5 h-9 px-2.5 rounded-md border border-zinc-700/70 bg-zinc-950/80 text-[12px] font-medium text-muted-foreground hover:text-foreground hover:border-zinc-500 backdrop-blur-md transition-colors cursor-pointer whitespace-nowrap"
      >
        {#if minimalHud}
          <Eye class="h-3.5 w-3.5" />
          <span>HUD: Min</span>
        {:else}
          <EyeOff class="h-3.5 w-3.5" />
          <span>HUD: Full</span>
        {/if}
      </button>

      <button
        type="button"
        onclick={() => mcStore.setBroadcastMode(false)}
        title="Return to Standard Cockpit (B / Esc)"
        class="inline-flex items-center gap-1.5 h-9 px-3 rounded-md border border-zinc-600/80 bg-zinc-900/85 text-[12px] font-medium text-foreground hover:bg-zinc-800 backdrop-blur-md transition-colors cursor-pointer whitespace-nowrap"
      >
        <Minimize2 class="h-3.5 w-3.5" />
        <span>Standard Cockpit</span>
      </button>
    </div>
  </div>

  <!-- Auto-Cut Transition Callout Pill -->
  {#if cutBannerVisible}
    <div
      class="pointer-events-none absolute top-[66px] left-1/2 -translate-x-1/2 px-3.5 py-1.5 rounded-full border border-sky-400/50 bg-zinc-950/90 text-sky-300 tabular-mono text-[11px] font-semibold tracking-[0.08em] uppercase shadow-lg"
    >
      {cutBannerText}
    </div>
  {/if}

  <!-- Active Handover Quick-Continue Pill (keeps operator safe while watching Broadcast Mode) -->
  {#if activeRun?.status === "HANDOVER"}
    <div
      class="pointer-events-auto absolute top-[68px] left-1/2 -translate-x-1/2 max-w-[90vw] px-4 py-2 rounded-md border border-[color:var(--status-warn-border)] bg-zinc-950/92 backdrop-blur-md shadow-2xl flex items-center gap-3"
      role="alert"
    >
      <span class="h-2 w-2 rounded-full bg-[var(--status-warn)] shrink-0"></span>
      <span class="text-[12.5px] text-amber-100 truncate">
        {activeRun.handover_prompt || "Operator action required. Press Continue when ready."}
      </span>
      {#if onContinueHandover}
        <button
          type="button"
          disabled={actionBusy}
          onclick={onContinueHandover}
          class="shrink-0 h-7 px-3 rounded-xs bg-[var(--status-warn)] text-zinc-950 text-[11.5px] font-semibold hover:opacity-90 disabled:opacity-50 cursor-pointer"
        >
          Continue (Enter)
        </button>
      {/if}
    </div>
  {/if}

  <!-- Slide-over photo_ops Quick Drawer -->
  {#if photoDrawerOpen}
    <aside
      class="pointer-events-auto fixed top-16 right-4 w-[330px] max-h-[calc(100vh-220px)] rounded-md border border-zinc-700 bg-popover/95 backdrop-blur-md shadow-2xl flex flex-col overflow-hidden z-[45]"
      aria-label="Broadcast photo_ops drawer"
    >
      <div class="px-3 py-2.5 border-b border-border flex items-center justify-between gap-2">
        <div class="flex items-center gap-2 min-w-0">
          <span class="text-[11px] font-semibold uppercase tracking-[0.07em] text-foreground truncate">
            photo_ops
          </span>
          <span class="tabular-mono text-[10.5px] text-muted-foreground">
            ({mcStore.photos.length})
          </span>
        </div>
        <div class="flex items-center gap-1.5">
          {#if mcStore.photosTotalStagedCount > 0}
            <button
              type="button"
              disabled={mcStore.photoArchiving}
              onclick={() => mcStore.archivePhotos("all")}
              class="inline-flex items-center gap-1 h-6 px-2 rounded-xs border border-[color:var(--status-warn-border)] bg-[color:var(--status-warn-bg)] text-amber-200 text-[10px] font-medium cursor-pointer"
            >
              <Archive class="h-3 w-3" />
              <span>Archive ({mcStore.photosTotalStagedCount})</span>
            </button>
          {/if}
          <button
            type="button"
            onclick={() => (photoDrawerOpen = false)}
            class="h-6 w-6 inline-flex items-center justify-center rounded-xs text-muted-foreground hover:text-foreground cursor-pointer"
            aria-label="Close photo drawer"
          >
            <X class="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      <div class="p-2 overflow-y-auto flex flex-col gap-1.5">
        {#if mcStore.photos.length === 0}
          <div class="py-8 text-center text-[12px] text-muted-foreground">
            No photos yet. Press Photo to capture HUD-free PNGs.
          </div>
        {:else}
          {#each mcStore.photos.slice(0, 24) as shot (shot.id)}
            <button
              type="button"
              onclick={() => mcStore.openPhotoLightbox(shot.id)}
              class="w-full flex items-center gap-2.5 p-1.5 rounded-xs border border-zinc-800 bg-zinc-950/85 hover:border-zinc-600 text-left cursor-pointer transition-colors"
            >
              <img
                src={shot.url}
                alt={shot.label || shot.filename}
                loading="lazy"
                class="w-16 h-10 object-cover rounded-xs border border-zinc-800 shrink-0 bg-black"
              />
              <div class="min-w-0 flex-1">
                <div class="tabular-mono text-[11px] font-medium text-foreground truncate">
                  {shot.filename}
                </div>
                <div class="mt-0.5 flex items-center gap-1.5 text-[9.5px] tabular-mono">
                  <span class="text-muted-foreground uppercase">{shot.source}</span>
                  <span
                    class="rounded-xs px-1 py-0 uppercase font-semibold {shot.status === 'archived_webp'
                      ? 'text-emerald-300 bg-[color:var(--status-go-bg)]'
                      : 'text-amber-200 bg-[color:var(--status-warn-bg)]'}"
                  >
                    {shot.status === "archived_webp" ? "WEBP" : "STAGED PNG"}
                  </span>
                </div>
              </div>
            </button>
          {/each}
        {/if}
      </div>
    </aside>
  {/if}

  <!-- BOTTOM SPACEX-STYLE FRAMING DOCK -->
  <div
    class="absolute left-4 right-4 bottom-4 grid grid-cols-1 lg:grid-cols-[minmax(300px,375px)_minmax(300px,1fr)_minmax(260px,335px)] items-end gap-4"
  >
    <!-- BOTTOM-LEFT: Arc Gauges + Metrics + Propellant/Throttle/G-Load Bars -->
    <div class="pointer-events-auto flex flex-col gap-2.5">
      <div class="flex items-end gap-3">
        <!-- Velocity Arc Gauge -->
        <div class="relative w-[146px] h-[112px] flex flex-col items-center justify-end pb-1.5">
          <svg viewBox="0 0 150 115" class="absolute inset-0 w-full h-full overflow-visible" aria-hidden="true">
            <path
              d="M 18 98 A 60 60 0 1 1 132 98"
              fill="none"
              stroke="rgba(63,63,70,0.55)"
              stroke-width="6"
              stroke-linecap="round"
            />
            <path
              d="M 18 98 A 60 60 0 1 1 132 98"
              fill="none"
              stroke="#fafafa"
              stroke-width="6"
              stroke-linecap="round"
              stroke-dasharray={ARC_LEN}
              stroke-dashoffset={velArcOffset}
              style="transition: stroke-dashoffset 80ms linear;"
            />
          </svg>
          <div class="tabular-mono text-[23px] font-bold tracking-tight leading-none text-foreground">
            {displaySpeedVal}
          </div>
          <div class="mt-1 flex items-center gap-1 tabular-mono text-[10px] text-muted-foreground uppercase tracking-wider">
            <span>{velUnit === "ms" ? "m/s" : "km/h"}</span>
            <button
              type="button"
              onclick={() => (velUnit = velUnit === "ms" ? "kmh" : "ms")}
              title="Toggle velocity units (m/s or km/h)"
              class="px-1 py-0 rounded-xs border border-zinc-700 bg-zinc-900/80 text-[9px] text-zinc-300 hover:text-foreground hover:border-zinc-500 cursor-pointer"
            >
              {velUnit === "ms" ? "km/h" : "m/s"}
            </button>
          </div>
          <div class="mt-1 text-[9.5px] font-semibold uppercase tracking-[0.12em] text-zinc-500">
            {effectiveMode === "ground" ? "Surface Speed" : "Orbital Speed"}
          </div>
        </div>

        <!-- Altitude Arc Gauge -->
        <div class="relative w-[146px] h-[112px] flex flex-col items-center justify-end pb-1.5">
          <svg viewBox="0 0 150 115" class="absolute inset-0 w-full h-full overflow-visible" aria-hidden="true">
            <path
              d="M 18 98 A 60 60 0 1 1 132 98"
              fill="none"
              stroke="rgba(63,63,70,0.55)"
              stroke-width="6"
              stroke-linecap="round"
            />
            <path
              d="M 18 98 A 60 60 0 1 1 132 98"
              fill="none"
              stroke="#67e8f9"
              stroke-width="6"
              stroke-linecap="round"
              stroke-dasharray={ARC_LEN}
              stroke-dashoffset={altArcOffset}
              style="transition: stroke-dashoffset 80ms linear;"
            />
          </svg>
          <div class="tabular-mono text-[23px] font-bold tracking-tight leading-none text-foreground">
            {altDisplay.val}
          </div>
          <div class="mt-1 tabular-mono text-[10px] text-muted-foreground uppercase tracking-wider">
            {altDisplay.unit}
          </div>
          <div class="mt-1 text-[9.5px] font-semibold uppercase tracking-[0.12em] text-zinc-500">
            Altitude
          </div>
        </div>
      </div>

      {#if !minimalHud}
        <!-- 4-Cell Secondary Telemetry Strip -->
        <div class="grid grid-cols-4 gap-1.5 px-2.5 py-2 rounded-md border border-zinc-700/60 bg-zinc-950/75 backdrop-blur-md">
          <div>
            <div class="text-[9px] font-semibold uppercase tracking-[0.08em] text-zinc-500">Apoapsis</div>
            <div class="tabular-mono text-[12.5px] font-semibold text-foreground whitespace-nowrap">
              {vessel ? formatAltCompact(vessel.apoapsis_m) : "—"}
            </div>
          </div>
          <div>
            <div class="text-[9px] font-semibold uppercase tracking-[0.08em] text-zinc-500">Periapsis</div>
            <div class="tabular-mono text-[12.5px] font-semibold text-foreground whitespace-nowrap">
              {vessel ? formatAltCompact(vessel.periapsis_m) : "—"}
            </div>
          </div>
          <div>
            <div class="text-[9px] font-semibold uppercase tracking-[0.08em] text-zinc-500">Pitch</div>
            <div class="tabular-mono text-[12.5px] font-semibold text-foreground whitespace-nowrap">
              {vessel ? `${vessel.pitch_deg >= 0 ? "+" : ""}${vessel.pitch_deg.toFixed(1)}°` : "—"}
            </div>
          </div>
          <div>
            <div class="text-[9px] font-semibold uppercase tracking-[0.08em] text-zinc-500">G-Load</div>
            <div class="tabular-mono text-[12.5px] font-semibold text-foreground whitespace-nowrap">
              {vessel ? `${gLoad.toFixed(2)} g` : "—"}
            </div>
          </div>
        </div>
      {/if}

      <!-- Compact Throttle + Stage Propellant + G-Load Bars -->
      <div class="px-2.5 py-2 rounded-md border border-zinc-700/60 bg-zinc-950/75 backdrop-blur-md flex flex-col gap-1.5">
        <div class="grid grid-cols-[84px_1fr_44px] items-center gap-2 text-[10.5px]">
          <span class="font-semibold uppercase tracking-[0.06em] text-muted-foreground truncate">Throttle</span>
          <div class="h-[5px] rounded-full bg-zinc-800 overflow-hidden">
            <div
              class="h-full rounded-full bg-gradient-to-r from-emerald-500 to-emerald-300 transition-[width] duration-75"
              style="width: {throttlePct}%;"
            ></div>
          </div>
          <span class="tabular-mono text-right text-foreground">{throttlePct}%</span>
        </div>

        <div class="grid grid-cols-[84px_1fr_44px] items-center gap-2 text-[10.5px]">
          <span class="font-semibold uppercase tracking-[0.06em] text-muted-foreground truncate" title={primaryProp.label}>
            {primaryProp.label}
          </span>
          <div class="h-[5px] rounded-full bg-zinc-800 overflow-hidden">
            <div
              class="h-full rounded-full transition-[width] duration-150 {primaryProp.pct <= 5
                ? 'bg-[var(--status-danger)]'
                : primaryProp.pct <= 15
                  ? 'bg-[var(--status-warn)]'
                  : 'bg-gradient-to-r from-zinc-400 to-zinc-100'}"
              style="width: {primaryProp.pct.toFixed(1)}%;"
            ></div>
          </div>
          <span class="tabular-mono text-right text-foreground">{Math.round(primaryProp.pct)}%</span>
        </div>

        <div class="grid grid-cols-[84px_1fr_44px] items-center gap-2 text-[10.5px]">
          <span class="font-semibold uppercase tracking-[0.06em] text-muted-foreground truncate">G-Load</span>
          <div class="h-[5px] rounded-full bg-zinc-800 overflow-hidden">
            <div
              class="h-full rounded-full transition-[width] duration-100 {gLoad >= 5.0
                ? 'bg-[var(--status-danger)]'
                : gLoad >= 3.5
                  ? 'bg-[var(--status-warn)]'
                  : 'bg-sky-300'}"
              style="width: {gLoadPct.toFixed(1)}%;"
            ></div>
          </div>
          <span class="tabular-mono text-right text-foreground">{gLoad.toFixed(1)}g</span>
        </div>
      </div>
    </div>

    <!-- BOTTOM-CENTER: Large T+ / T- Mission Clock + Phase Callout + Milestones -->
    <div class="pointer-events-auto flex flex-col items-center gap-2 justify-self-center w-full max-w-[540px]">
      <div class="inline-flex items-center gap-2 px-3 py-1 rounded-full border border-zinc-700/75 bg-zinc-950/80 backdrop-blur-md text-[11px] font-semibold tracking-[0.1em] uppercase text-zinc-200">
        <span
          class="h-1.5 w-1.5 rounded-full {activeRun?.status === 'HANDOVER'
            ? 'bg-[var(--status-warn)]'
            : telemetry.connected
              ? 'bg-[var(--status-go)]'
              : 'bg-zinc-600'}"
        ></span>
        <span class="truncate max-w-[420px]">{phaseCallout}</span>
      </div>

      <div
        class="tabular-mono font-bold leading-none tracking-[0.04em] text-foreground"
        style="font-size: clamp(32px, 3.8vw, 48px); text-shadow: 0 2px 24px rgba(0,0,0,0.92);"
      >
        <span class="text-muted-foreground font-medium mr-1">{clockParts.sign}</span><span>{clockParts.digits}</span>
      </div>

      {#if !minimalHud}
        <div
          class="w-full flex items-center justify-between gap-1 px-2 py-1.5 rounded-md border border-zinc-700/60 bg-zinc-950/75 backdrop-blur-md"
          aria-label="Mission milestones"
        >
          {#each milestones as ms (ms.label)}
            <div
              class="flex-1 min-w-0 py-1 px-1 rounded-xs flex flex-col items-center gap-1 tabular-mono text-[9.5px] uppercase tracking-wider {ms.state === 'active'
                ? 'bg-white/10 text-foreground font-semibold'
                : ms.state === 'passed'
                  ? 'text-muted-foreground'
                  : 'text-zinc-600'}"
            >
              <span
                class="h-[7px] w-[7px] rounded-full border {ms.state === 'active'
                  ? 'bg-[var(--status-go)] border-emerald-300 shadow-[0_0_8px_rgba(34,197,94,0.85)]'
                  : ms.state === 'passed'
                    ? 'bg-zinc-400 border-zinc-100'
                    : 'bg-zinc-800 border-zinc-700'}"
              ></span>
              <span class="truncate max-w-full">{ms.label}</span>
            </div>
          {/each}
        </div>
      {/if}
    </div>

    <!-- BOTTOM-RIGHT: Attitude Silhouette & Stage Telemetry Card -->
    {#if !minimalHud}
      <div class="pointer-events-auto justify-self-end w-full max-w-[335px] hidden lg:flex flex-col gap-2">
        <div class="p-3 rounded-md border border-zinc-700/65 bg-zinc-950/80 backdrop-blur-md flex items-center gap-3">
          <!-- Rotating Rocket Attitude Glyph -->
          <div
            class="w-[64px] h-[64px] rounded-full border border-zinc-700/75 flex items-center justify-center shrink-0"
            style="background: radial-gradient(circle, rgba(39,39,42,0.45) 0%, rgba(9,9,11,0.92) 76%);"
            title="Live pitch silhouette"
          >
            <svg viewBox="-36 -36 72 72" width="58" height="58" aria-hidden="true">
              <line x1="-26" y1="0" x2="26" y2="0" stroke="rgba(161,161,170,0.25)" stroke-dasharray="2 2" />
              <line x1="0" y1="-26" x2="0" y2="26" stroke="rgba(161,161,170,0.18)" />
              <g transform="rotate({90 - (vessel?.pitch_deg ?? 90)})">
                {#if (vessel?.throttle ?? 0) > 0.02}
                  <polygon
                    points="-4,15 4,15 0,{18 + Math.round((vessel?.throttle ?? 0) * 14)}"
                    fill="#22c55e"
                    opacity="0.9"
                  />
                {/if}
                <path d="M 0 -22 L 5 -10 L 5 14 L -5 14 L -5 -10 Z" fill="#fafafa" />
                <polygon points="-5,8 -10,16 -5,15" fill="#a1a1aa" />
                <polygon points="5,8 10,16 5,15" fill="#a1a1aa" />
              </g>
            </svg>
          </div>

          <div class="min-w-0 flex-1 flex flex-col gap-0.5">
            <div class="text-[12px] font-semibold uppercase tracking-[0.04em] text-foreground truncate">
              {vessel ? `Stage ${vessel.current_stage} · ${vessel.body}` : "Vehicle Standby"}
            </div>
            <div class="tabular-mono text-[11px] text-muted-foreground truncate">
              {#if vessel && vessel.stage_dv_ms !== null}
                Δv {Math.round(vessel.stage_dv_ms).toLocaleString()} m/s
                {#if vessel.local_twr !== null}
                  · TWR {vessel.local_twr.toFixed(2)}
                {/if}
              {:else if vessel}
                {vessel.biome || vessel.situation}
              {:else}
                Awaiting flight telemetry
              {/if}
            </div>
            <div class="mt-1 flex items-center gap-3 tabular-mono text-[10.5px] text-zinc-300">
              <span>HDG {vessel ? `${Math.round(((vessel.heading_deg % 360) + 360) % 360).toString().padStart(3, "0")}°` : "—"}</span>
              <span>INC {vessel ? `${(vessel.inc_deg || vessel.inclination_deg || 0).toFixed(1)}°` : "—"}</span>
              {#if vessel?.next_orbit}
                <span class="text-sky-300 truncate">→ {vessel.next_orbit.body}</span>
              {/if}
            </div>
          </div>
        </div>
      </div>
    {/if}
  </div>
</div>
