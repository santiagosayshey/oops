<script lang="ts">
  import { mcStore } from "$lib/stores/mc.svelte";
  import type { Live3DViewMode, ResourceLevel, RunInfo } from "$lib/types/mc";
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

  const telemetry = $derived(mcStore.displayTelemetry);
  const vessel = $derived(telemetry.vessel);
  const guidance = $derived(telemetry.guidance ?? null);
  const effectiveMode = $derived(mcStore.effective3dViewMode);
  const viewMode = $derived(mcStore.live3dViewMode);
  const gLoad = $derived(mcStore.liveGLoad);
  const canCapture = $derived(telemetry.connected && telemetry.scene === "flight");

  const AEROSPACE_ACRONYMS = new Set([
    "LKO",
    "KSC",
    "MECO",
    "SECO",
    "SOI",
    "RCS",
    "SAS",
    "SSTO",
    "EVA",
    "LES",
    "FITH",
    "ALR",
    "PRS",
    "TWR",
    "DV",
    "VAB",
    "SPH",
    "IAF",
    "OM",
    "SM",
    "CM",
    "AP",
    "PE",
    "OOPS",
    "FT",
    "FT1",
    "FT2",
    "FT3",
    "FT1B",
    "FT2B",
    "S1",
    "S2",
    "S3",
  ]);
  const MINOR_WORDS = new Set(["to", "of", "at", "in", "on", "for", "and", "or", "by", "from", "with", "via"]);

  function formatBroadcastLabel(raw: string): string {
    const cleaned = raw.trim().replace(/\.py$/i, "");
    if (!cleaned) return "";
    const parts = cleaned.split(/[_\s]+/).filter(Boolean);
    return parts
      .map((word, idx) => {
        const upper = word.toUpperCase();
        const lower = word.toLowerCase();
        if (AEROSPACE_ACRONYMS.has(upper) || /^(FT|M|F|S)\d+[A-Z]?$/i.test(word)) {
          return upper;
        }
        if (word.includes("-")) {
          return word
            .split("-")
            .map((seg) => {
              const segUp = seg.toUpperCase();
              if (AEROSPACE_ACRONYMS.has(segUp) || /^(FT|M|F|S)\d+[A-Z]?$/i.test(seg)) return segUp;
              return seg ? seg[0].toUpperCase() + seg.slice(1).toLowerCase() : "";
            })
            .join("-");
        }
        if (idx > 0 && MINOR_WORDS.has(lower)) return lower;
        return lower[0].toUpperCase() + lower.slice(1);
      })
      .join(" ");
  }

  const SITUATION_MAP: Record<string, string> = {
    pre_launch: "Pre-Launch",
    sub_orbital: "Sub-Orbital",
    orbiting: "Orbiting",
    flying: "Atmospheric Flight",
    landed: "Landed",
    splashed: "Splashed Down",
    escaping: "Escape Trajectory",
    docked: "Docked",
  };

  const SCENE_MAP: Record<string, string> = {
    space_center: "Space Center",
    flight: "Flight",
    tracking_station: "Tracking Station",
    editor_vab: "VAB",
    editor_sph: "SPH",
    mission_control: "Mission Control",
    administration: "Admin",
    research_and_development: "R&D",
    astronaut_complex: "Astronaut Complex",
  };

  function formatSituation(raw: string): string {
    const key = (raw || "").trim().toLowerCase();
    return SITUATION_MAP[key] ?? (key ? formatBroadcastLabel(key) : "");
  }

  function formatScene(raw: string): string {
    const key = (raw || "").trim().toLowerCase();
    return SCENE_MAP[key] ?? (key ? formatBroadcastLabel(key) : "Offline");
  }

  // Mission & Vehicle identity for Top-Left badge and Bottom-Center tagline
  const missionTitle = $derived.by(() => {
    if (activeRun) return formatBroadcastLabel(activeRun.script);
    if (vessel) return vessel.name;
    return "Standby";
  });

  const vehicleSubtitle = $derived.by(() => {
    if (!vessel) {
      return telemetry.connected ? `Scene · ${formatScene(telemetry.scene)}` : "kRPC Offline · Awaiting Telemetry";
    }
    const sit = formatSituation(vessel.situation);
    const parts: string[] = [];
    if (activeRun) parts.push(vessel.name);
    parts.push(vessel.body);
    if (sit) parts.push(sit);
    if (!activeRun && vessel.biome && (vessel.situation === "landed" || vessel.situation === "splashed")) {
      parts.push(vessel.biome);
    }
    return parts.join(" · ");
  });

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

  // 240-deg arc centered at (76, 66) with radius 56: sweep from 150deg to 390deg
  // Arc length = 56 * (240 * pi / 180) = 234.572
  const GAUGE_ARC_PATH = "M 27.5 94 A 56 56 0 1 1 124.5 94";
  const GAUGE_ARC_LEN = 234.6;

  // Precomputed outer scale ticks (13 evenly spaced marks along 150deg -> 390deg)
  const GAUGE_TICKS = Array.from({ length: 13 }, (_, i) => {
    const deg = 150 + (i * 240) / 12;
    const rad = (deg * Math.PI) / 180;
    const isMajor = i % 3 === 0;
    const rInner = isMajor ? 62.5 : 63.5;
    const rOuter = isMajor ? 67.5 : 66.2;
    return {
      x1: (76 + rInner * Math.cos(rad)).toFixed(1),
      y1: (66 + rInner * Math.sin(rad)).toFixed(1),
      x2: (76 + rOuter * Math.cos(rad)).toFixed(1),
      y2: (66 + rOuter * Math.sin(rad)).toFixed(1),
      major: isMajor,
    };
  });

  const velArcOffset = $derived.by(() => {
    const maxRef = effectiveMode === "transfer" ? 4200 : 2500;
    const frac = Math.max(0, Math.min(1, rawSpeedMs / maxRef));
    return GAUGE_ARC_LEN * (1 - frac);
  });

  const altMeters = $derived(vessel ? (effectiveMode === "ground" ? vessel.alt_agl_m : vessel.alt_asl_m) : 0);
  const altDisplay = $derived.by(() => {
    const abs = Math.abs(altMeters);
    if (abs >= 1_000_000) return { val: (altMeters / 1_000_000).toFixed(2), unit: "Mm" };
    if (abs >= 10_000) return { val: (altMeters / 1000).toFixed(1), unit: "km" };
    if (abs >= 1000) return { val: (altMeters / 1000).toFixed(2), unit: "km" };
    return { val: Math.round(altMeters).toLocaleString(), unit: "m" };
  });

  // Log-scaled altitude arc (0 m -> 10 km -> 100 km -> 500+ km)
  const altArcOffset = $derived.by(() => {
    const km = Math.max(0, altMeters / 1000);
    const frac = Math.max(0, Math.min(1, Math.log10(1 + km) / Math.log10(1 + 500)));
    return GAUGE_ARC_LEN * (1 - frac);
  });

  // Primary stage propellant bar
  const primaryProp = $derived.by<{ label: string; pct: number }>(() => {
    const resList: ResourceLevel[] = vessel?.resources ?? [];
    const prefOrder = ["LiquidFuel", "LqdMethane", "LqdHydrogen", "MonoPropellant", "ElectricCharge"];
    for (const key of prefOrder) {
      const found = resList.find((r) => r.name === key && r.max_amount > 0);
      if (found) {
        const cleanLabel = (found.label || found.name)
          .replace(/^LiquidFuel$/i, "Liquid Fuel")
          .replace(/^MonoPropellant$/i, "Monoprop")
          .replace(/^ElectricCharge$/i, "Electric");
        return {
          label: cleanLabel,
          pct: Math.max(0, Math.min(100, (found.amount / found.max_amount) * 100)),
        };
      }
    }
    return { label: "Propellant", pct: 0 };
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

  // Prominent current-phase broadcast callout (never awkwardly clipped)
  const phaseCallout = $derived.by(() => {
    if (activeRun?.status === "HANDOVER") return "Operator Handover · Awaiting Continue";
    if (activeRun?.status === "DONE") return "Mission Complete";
    if (guidance?.phase) return formatBroadcastLabel(guidance.phase);
    if (activeRun?.current_step) return formatBroadcastLabel(activeRun.current_step);
    if (!vessel) return telemetry.connected ? formatScene(telemetry.scene) : "Awaiting Live Telemetry";
    const sit = (vessel.situation || "").toLowerCase();
    if (sit === "pre_launch") return `Pad Standby · ${vessel.body}`;
    if (sit === "landed" || sit === "splashed") return `${formatSituation(sit)} · ${vessel.body}`;
    if (effectiveMode === "transfer") return `Transfer Trajectory · ${vessel.body}`;
    if (effectiveMode === "orbital") return `Orbital Flight · ${vessel.body}`;
    return vessel.throttle > 0.02
      ? `Powered Ascent · ${vessel.body}`
      : `Atmospheric Flight · ${vessel.body}`;
  });

  // SpaceX-style full-width bottom trajectory rail (windowed to <= 5 milestones so titles NEVER clip)
  interface MilestoneNode {
    key: string;
    index: number;
    label: string;
    state: "passed" | "active" | "pending";
  }

  const railModel = $derived.by(() => {
    if (activeRun && activeRun.steps.length > 0) {
      const steps = activeRun.steps;
      const total = steps.length;
      const curIdx = activeRun.current_step ? steps.indexOf(activeRun.current_step) : -1;
      const seenIndices = steps
        .map((s, idx) => (activeRun.steps_seen.includes(s) ? idx : -1))
        .filter((i) => i >= 0);
      const lastSeenIdx = seenIndices.length > 0 ? Math.max(...seenIndices) : -1;
      const focusIdx = curIdx >= 0 ? curIdx : lastSeenIdx >= 0 ? lastSeenIdx : 0;

      const maxVisible = 5;
      let start = 0;
      if (total > maxVisible) {
        start = Math.max(0, Math.min(total - maxVisible, focusIdx - 2));
      }
      const end = Math.min(total, start + maxVisible);
      const visible: MilestoneNode[] = [];
      for (let i = start; i < end; i++) {
        const step = steps[i];
        const isCur = activeRun.current_step === step && activeRun.status !== "DONE";
        const isDone =
          activeRun.status === "DONE"
            ? activeRun.steps_seen.includes(step)
            : activeRun.steps_seen.includes(step) && !isCur;
        visible.push({
          key: `${i}-${step}`,
          index: i + 1,
          label: formatBroadcastLabel(step),
          state: isCur ? "active" : isDone ? "passed" : "pending",
        });
      }

      // Compute track fill fraction across the visible rail nodes
      let progressFrac = 0;
      if (visible.length > 1) {
        const activeLocal = visible.findIndex((m) => m.state === "active");
        if (activeLocal >= 0) {
          progressFrac = activeLocal / (visible.length - 1);
        } else {
          let lastPassed = -1;
          for (let j = 0; j < visible.length; j++) {
            if (visible[j].state === "passed") lastPassed = j;
          }
          progressFrac = lastPassed >= 0 ? lastPassed / (visible.length - 1) : 0;
        }
      } else if (visible.length === 1 && visible[0].state !== "pending") {
        progressFrac = 1;
      }

      return {
        nodes: visible,
        hiddenBefore: start,
        hiddenAfter: total - end,
        stepCounter:
          curIdx >= 0
            ? `Step ${curIdx + 1} / ${total}`
            : activeRun.status === "DONE"
              ? `${total} / ${total} Complete`
              : `${seenIndices.length} / ${total}`,
        progressPct: Math.max(0, Math.min(100, progressFrac * 100)),
      };
    }

    // Free-flight milestone sequence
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
    const freeLabels = ["Launch Pad", "Powered Ascent", "Upper Atmosphere", "Orbit Insertion", "Transfer"];
    const nodes: MilestoneNode[] = freeLabels.map((label, idx) => ({
      key: `free-${idx}`,
      index: idx + 1,
      label,
      state: idx < stageIdx ? "passed" : idx === stageIdx ? "active" : "pending",
    }));
    const progressPct = stageIdx <= 0 ? 0 : (stageIdx / (freeLabels.length - 1)) * 100;
    return {
      nodes,
      hiddenBefore: 0,
      hiddenAfter: 0,
      stepCounter: null as string | null,
      progressPct,
    };
  });

  function formatAltCompact(m: number): string {
    if (!Number.isFinite(m)) return "—";
    const abs = Math.abs(m);
    if (abs >= 1_000_000) return `${(m / 1_000_000).toFixed(2)} Mm`;
    if (abs >= 10_000) return `${(m / 1000).toFixed(1)} km`;
    if (abs >= 1000) return `${(m / 1000).toFixed(2)} km`;
    return `${Math.round(m)} m`;
  }

  function formatHeading(deg: number): string {
    const norm = ((deg % 360) + 360) % 360;
    return `${Math.round(norm).toString().padStart(3, "0")}°`;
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

<!-- Cinema-grade top edge vignette so top controls stay crisp over bright horizons -->
<div
  class="pointer-events-none fixed top-0 left-0 right-0 h-[128px] z-[41]"
  style="background: linear-gradient(180deg, rgba(5,6,9,0.82) 0%, rgba(5,6,9,0.34) 55%, transparent 100%);"
></div>

<div class="pointer-events-none fixed inset-0 z-[42] select-none flex flex-col justify-between">
  <!-- TOP FRAMING BAR -->
  <div class="px-6 pt-5 flex items-start justify-between gap-4 flex-wrap">
    <!-- Top-Left: Spacious Mission / Vehicle Broadcast Chyron -->
    <div
      class="pointer-events-auto flex items-stretch gap-3.5 px-4 py-2.5 rounded-lg border border-white/[0.11] bg-zinc-950/72 backdrop-blur-md shadow-[0_8px_32px_rgba(0,0,0,0.48)] max-w-[min(520px,calc(100vw-48px))]"
    >
      <span
        class="w-[3px] rounded-full shrink-0 {telemetry.connected
          ? activeRun?.status === 'HANDOVER'
            ? 'bg-amber-400 shadow-[0_0_10px_rgba(245,158,11,0.8)]'
            : 'bg-emerald-400 shadow-[0_0_10px_rgba(52,211,153,0.75)]'
          : 'bg-zinc-600'}"
        aria-hidden="true"
      ></span>

      <div class="min-w-0 flex flex-col gap-0.5">
        <div class="flex items-center gap-2">
          <span class="text-[10px] font-semibold uppercase tracking-[0.16em] text-zinc-400">
            OOPS Broadcast
          </span>
          {#if telemetry.warp_factor > 1}
            <span
              class="rounded-xs px-1.5 py-0.5 tabular-mono text-[9.5px] font-semibold tracking-wider border border-amber-400/40 bg-amber-500/15 text-amber-200 leading-none"
            >
              {telemetry.warp_factor}×{telemetry.physics_warp ? " PHYS" : ""}
            </span>
          {/if}
        </div>
        <div class="text-[15px] font-semibold tracking-[-0.01em] text-white leading-snug">
          {missionTitle}
        </div>
        <div class="text-[11.5px] text-zinc-400 leading-snug">
          {vehicleSubtitle}
        </div>
      </div>
    </div>

    <!-- Top-Right: Clean View-Mode Pills + Reset + HUD + Exit Broadcast -->
    <div class="pointer-events-auto flex items-center gap-2 flex-wrap justify-end">
      <!-- Unobtrusive 3D View Switcher: Auto | Ground | Orbital | Transfer -->
      <div
        class="inline-flex items-center h-9 p-1 gap-0.5 rounded-lg border border-white/[0.10] bg-zinc-950/72 backdrop-blur-md shadow-[0_4px_20px_rgba(0,0,0,0.35)]"
        role="group"
        aria-label="Broadcast 3D view mode"
      >
        {#each [
          { id: "auto", label: "Auto" },
          { id: "ground", label: "Ground" },
          { id: "orbital", label: "Orbital" },
          { id: "transfer", label: "Transfer" },
        ] as opt (opt.id)}
          <button
            type="button"
            onclick={() => handleViewSelect(opt.id as Live3DViewMode)}
            aria-pressed={viewMode === opt.id}
            class="h-7 px-2.5 rounded-md text-[11.5px] font-medium transition-all cursor-pointer whitespace-nowrap {viewMode === opt.id
              ? 'bg-white text-zinc-950 font-semibold shadow-xs'
              : 'text-zinc-400 hover:text-white hover:bg-white/[0.06]'}"
          >
            {opt.label}
          </button>
        {/each}
      </div>

      {#if !minimalHud}
        <button
          type="button"
          onclick={onResetCamera}
          title="Reset 3D camera (R)"
          class="inline-flex items-center gap-1.5 h-9 px-3 rounded-lg border border-white/[0.10] bg-zinc-950/72 text-[12px] font-medium text-zinc-300 hover:text-white hover:border-white/25 hover:bg-zinc-900/85 backdrop-blur-md transition-colors cursor-pointer whitespace-nowrap"
        >
          <RotateCcw class="h-3.5 w-3.5" />
          <span>Reset</span>
        </button>
      {/if}

      <button
        type="button"
        onclick={() => (minimalHud = !minimalHud)}
        title="Toggle minimal broadcast HUD (H)"
        class="inline-flex items-center gap-1.5 h-9 px-3 rounded-lg border border-white/[0.10] bg-zinc-950/72 text-[12px] font-medium text-zinc-300 hover:text-white hover:border-white/25 hover:bg-zinc-900/85 backdrop-blur-md transition-colors cursor-pointer whitespace-nowrap"
      >
        {#if minimalHud}
          <Eye class="h-3.5 w-3.5" />
          <span>Full HUD</span>
        {:else}
          <EyeOff class="h-3.5 w-3.5" />
          <span>Clean View</span>
        {/if}
      </button>

      <button
        type="button"
        onclick={() => mcStore.setBroadcastMode(false)}
        title="Exit Broadcast Mode (B / Esc)"
        class="inline-flex items-center gap-1.5 h-9 px-3.5 rounded-lg border border-white/[0.16] bg-zinc-900/85 text-[12px] font-medium text-white hover:bg-zinc-800 hover:border-white/30 backdrop-blur-md transition-colors cursor-pointer whitespace-nowrap shadow-[0_4px_20px_rgba(0,0,0,0.4)]"
      >
        <Minimize2 class="h-3.5 w-3.5" />
        <span>Exit Broadcast</span>
      </button>
    </div>
  </div>

  <!-- Active Handover Quick-Continue Banner (centered cleanly below top bar) -->
  {#if activeRun?.status === "HANDOVER"}
    <div
      class="pointer-events-auto self-center mt-2 max-w-[min(780px,92vw)] px-4 py-2.5 rounded-lg border border-amber-400/45 bg-zinc-950/90 backdrop-blur-md shadow-2xl flex items-center gap-3"
      role="alert"
    >
      <span class="h-2 w-2 rounded-full bg-amber-400 shadow-[0_0_8px_rgba(245,158,11,0.9)] shrink-0"></span>
      <span class="text-[12.5px] text-amber-100 leading-snug">
        {activeRun.handover_prompt || "Operator action required. Press Continue when ready."}
      </span>
      {#if onContinueHandover}
        <button
          type="button"
          disabled={actionBusy}
          onclick={onContinueHandover}
          class="shrink-0 h-7 px-3 rounded-md bg-amber-400 text-zinc-950 text-[11.5px] font-semibold hover:bg-amber-300 disabled:opacity-50 cursor-pointer transition-colors"
        >
          Continue (Enter)
        </button>
      {/if}
    </div>
  {/if}

  <!-- Slide-over photo_ops Quick Drawer -->
  {#if photoDrawerOpen}
    <aside
      class="pointer-events-auto fixed top-20 right-6 w-[336px] max-h-[calc(100vh-270px)] rounded-lg border border-white/[0.12] bg-zinc-950/92 backdrop-blur-xl shadow-2xl flex flex-col overflow-hidden z-[45]"
      aria-label="Broadcast photo_ops drawer"
    >
      <div class="px-3.5 py-2.5 border-b border-white/[0.08] flex items-center justify-between gap-2">
        <div class="flex items-center gap-2 min-w-0">
          <span class="text-[11px] font-semibold uppercase tracking-[0.1em] text-zinc-200 truncate">
            photo_ops
          </span>
          <span class="tabular-mono text-[10.5px] text-zinc-400">
            ({mcStore.photos.length})
          </span>
        </div>
        <div class="flex items-center gap-1.5">
          {#if mcStore.photosTotalStagedCount > 0}
            <button
              type="button"
              disabled={mcStore.photoArchiving}
              onclick={() => mcStore.archivePhotos("all")}
              class="inline-flex items-center gap-1 h-6 px-2 rounded-xs border border-amber-400/35 bg-amber-500/15 text-amber-200 text-[10px] font-medium cursor-pointer hover:bg-amber-500/25 transition-colors"
            >
              <Archive class="h-3 w-3" />
              <span>Archive ({mcStore.photosTotalStagedCount})</span>
            </button>
          {/if}
          <button
            type="button"
            onclick={() => (photoDrawerOpen = false)}
            class="h-6 w-6 inline-flex items-center justify-center rounded-xs text-zinc-400 hover:text-white cursor-pointer"
            aria-label="Close photo drawer"
          >
            <X class="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      <div class="p-2 overflow-y-auto flex flex-col gap-1.5">
        {#if mcStore.photos.length === 0}
          <div class="py-8 text-center text-[12px] text-zinc-400">
            No photos yet. Use the Photo shutter to capture HUD-free stills.
          </div>
        {:else}
          {#each mcStore.photos.slice(0, 24) as shot (shot.id)}
            <button
              type="button"
              onclick={() => mcStore.openPhotoLightbox(shot.id)}
              class="w-full flex items-center gap-2.5 p-1.5 rounded-md border border-white/[0.07] bg-white/[0.02] hover:bg-white/[0.06] hover:border-white/20 text-left cursor-pointer transition-colors"
            >
              <img
                src={shot.url}
                alt={shot.label || shot.filename}
                loading="lazy"
                class="w-16 h-10 object-cover rounded-xs border border-zinc-800 shrink-0 bg-black"
              />
              <div class="min-w-0 flex-1">
                <div class="tabular-mono text-[11px] font-medium text-zinc-100 truncate">
                  {shot.filename}
                </div>
                <div class="mt-0.5 flex items-center gap-1.5 text-[9.5px] tabular-mono">
                  <span class="text-zinc-400 uppercase">{shot.source}</span>
                  <span
                    class="rounded-xs px-1 py-0 uppercase font-semibold {shot.status === 'archived_webp'
                      ? 'text-emerald-300 bg-emerald-500/15'
                      : 'text-amber-200 bg-amber-500/15'}"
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

  <!-- SEAMLESS BOTTOM-ANCHORED SPACEX BROADCAST TELEMETRY BAR -->
  <div
    class="pointer-events-none relative w-full pt-14"
    style="background: linear-gradient(0deg, rgba(5,6,10,0.96) 0%, rgba(6,8,13,0.88) 48%, rgba(6,8,13,0.48) 78%, transparent 100%);"
  >
    <!-- Subtle horizon hairline framing the telemetry deck -->
    {#if !minimalHud}
      <div
        class="mx-6 mb-3.5 h-px bg-gradient-to-r from-transparent via-white/[0.13] to-transparent"
        aria-hidden="true"
      ></div>
    {/if}

    <div class="pointer-events-auto px-6 pb-4 flex flex-col gap-3.5">
      <!-- MAIN TELEMETRY ROW: Gauges (Left) · Clock + Phase (Center) · Stage + Ops (Right) -->
      <div
        class="grid grid-cols-1 lg:grid-cols-[minmax(330px,1.1fr)_minmax(280px,1fr)_minmax(330px,1.1fr)] items-end gap-5"
      >
        <!-- LEFT ZONE: Glowing Radial Arc Gauges (Speed + Altitude) & Hairline Orbital Strip -->
        <div class="flex flex-col gap-2">
          <div class="flex items-end gap-4">
            <!-- Velocity Radial Arc Gauge -->
            <div class="relative w-[152px] h-[112px] flex flex-col items-center justify-end pb-1">
              <svg viewBox="0 0 152 114" class="absolute inset-0 w-full h-full overflow-visible" aria-hidden="true">
                <!-- Outer radial tick ring -->
                {#each GAUGE_TICKS as tick, i (i)}
                  <line
                    x1={tick.x1}
                    y1={tick.y1}
                    x2={tick.x2}
                    y2={tick.y2}
                    stroke={tick.major ? "rgba(255,255,255,0.28)" : "rgba(255,255,255,0.12)"}
                    stroke-width={tick.major ? "1.25" : "1"}
                    stroke-linecap="round"
                  />
                {/each}
                <!-- Hairline inner ring -->
                <path
                  d="M 35 90 A 47 47 0 1 1 117 90"
                  fill="none"
                  stroke="rgba(255,255,255,0.06)"
                  stroke-width="1"
                />
                <!-- Track -->
                <path
                  d={GAUGE_ARC_PATH}
                  fill="none"
                  stroke="rgba(255,255,255,0.12)"
                  stroke-width="5.5"
                  stroke-linecap="round"
                />
                <!-- Soft luminous glow layer -->
                <path
                  d={GAUGE_ARC_PATH}
                  fill="none"
                  stroke="rgba(224,242,254,0.34)"
                  stroke-width="10.5"
                  stroke-linecap="round"
                  stroke-dasharray={GAUGE_ARC_LEN}
                  stroke-dashoffset={velArcOffset}
                  style="transition: stroke-dashoffset 110ms cubic-bezier(0.22, 1, 0.36, 1);"
                />
                <!-- Crisp primary arc -->
                <path
                  d={GAUGE_ARC_PATH}
                  fill="none"
                  stroke="#fafafa"
                  stroke-width="5.5"
                  stroke-linecap="round"
                  stroke-dasharray={GAUGE_ARC_LEN}
                  stroke-dashoffset={velArcOffset}
                  style="transition: stroke-dashoffset 110ms cubic-bezier(0.22, 1, 0.36, 1);"
                />
              </svg>
              <div
                class="tabular-mono text-[24px] font-bold tracking-tight leading-none text-white"
                style="text-shadow: 0 0 18px rgba(255,255,255,0.22);"
              >
                {displaySpeedVal}
              </div>
              <div class="mt-1 flex items-center gap-1.5 tabular-mono text-[10px] text-zinc-400 uppercase tracking-wider">
                <span>{velUnit === "ms" ? "m/s" : "km/h"}</span>
                <button
                  type="button"
                  onclick={() => (velUnit = velUnit === "ms" ? "kmh" : "ms")}
                  title="Switch speed units between m/s and km/h"
                  class="px-1.5 py-[1px] rounded-xs border border-white/15 bg-white/[0.06] text-[9px] text-zinc-200 hover:text-white hover:border-white/35 hover:bg-white/[0.12] transition-colors cursor-pointer"
                >
                  {velUnit === "ms" ? "km/h" : "m/s"}
                </button>
              </div>
              <div class="mt-1 text-[9.5px] font-semibold uppercase tracking-[0.14em] text-zinc-400">
                {effectiveMode === "ground" ? "Surface Speed" : "Orbital Speed"}
              </div>
            </div>

            <!-- Altitude Radial Arc Gauge -->
            <div class="relative w-[152px] h-[112px] flex flex-col items-center justify-end pb-1">
              <svg viewBox="0 0 152 114" class="absolute inset-0 w-full h-full overflow-visible" aria-hidden="true">
                <defs>
                  <linearGradient id="oops-alt-arc-grad" x1="0%" y1="100%" x2="100%" y2="0%">
                    <stop offset="0%" stop-color="#38bdf8" />
                    <stop offset="100%" stop-color="#a5f3fc" />
                  </linearGradient>
                </defs>
                <!-- Outer radial tick ring -->
                {#each GAUGE_TICKS as tick, i (i)}
                  <line
                    x1={tick.x1}
                    y1={tick.y1}
                    x2={tick.x2}
                    y2={tick.y2}
                    stroke={tick.major ? "rgba(103,232,249,0.34)" : "rgba(103,232,249,0.14)"}
                    stroke-width={tick.major ? "1.25" : "1"}
                    stroke-linecap="round"
                  />
                {/each}
                <!-- Hairline inner ring -->
                <path
                  d="M 35 90 A 47 47 0 1 1 117 90"
                  fill="none"
                  stroke="rgba(103,232,249,0.08)"
                  stroke-width="1"
                />
                <!-- Track -->
                <path
                  d={GAUGE_ARC_PATH}
                  fill="none"
                  stroke="rgba(255,255,255,0.12)"
                  stroke-width="5.5"
                  stroke-linecap="round"
                />
                <!-- Soft cyan glow layer -->
                <path
                  d={GAUGE_ARC_PATH}
                  fill="none"
                  stroke="rgba(56,189,248,0.34)"
                  stroke-width="10.5"
                  stroke-linecap="round"
                  stroke-dasharray={GAUGE_ARC_LEN}
                  stroke-dashoffset={altArcOffset}
                  style="transition: stroke-dashoffset 110ms cubic-bezier(0.22, 1, 0.36, 1);"
                />
                <!-- Crisp primary cyan arc -->
                <path
                  d={GAUGE_ARC_PATH}
                  fill="none"
                  stroke="url(#oops-alt-arc-grad)"
                  stroke-width="5.5"
                  stroke-linecap="round"
                  stroke-dasharray={GAUGE_ARC_LEN}
                  stroke-dashoffset={altArcOffset}
                  style="transition: stroke-dashoffset 110ms cubic-bezier(0.22, 1, 0.36, 1);"
                />
              </svg>
              <div
                class="tabular-mono text-[24px] font-bold tracking-tight leading-none text-white"
                style="text-shadow: 0 0 18px rgba(56,189,248,0.28);"
              >
                {altDisplay.val}
              </div>
              <div class="mt-1 tabular-mono text-[10px] text-sky-300/90 uppercase tracking-wider">
                {altDisplay.unit}
              </div>
              <div class="mt-1 text-[9.5px] font-semibold uppercase tracking-[0.14em] text-zinc-400">
                {effectiveMode === "ground" ? "Altitude AGL" : "Altitude ASL"}
              </div>
            </div>
          </div>

          <!-- Hairline Secondary Telemetry Readout (borderless, SpaceX-clean) -->
          {#if !minimalHud}
            <div class="flex items-center gap-4 pt-1 pl-1 text-[11px]">
              <div class="flex items-baseline gap-1.5">
                <span class="text-[9.5px] font-semibold uppercase tracking-[0.12em] text-zinc-500">AP</span>
                <span class="tabular-mono font-semibold text-zinc-100 whitespace-nowrap">
                  {vessel ? formatAltCompact(vessel.apoapsis_m) : "—"}
                </span>
              </div>
              <span class="h-3 w-px bg-white/[0.12]" aria-hidden="true"></span>
              <div class="flex items-baseline gap-1.5">
                <span class="text-[9.5px] font-semibold uppercase tracking-[0.12em] text-zinc-500">PE</span>
                <span class="tabular-mono font-semibold text-zinc-100 whitespace-nowrap">
                  {vessel ? formatAltCompact(vessel.periapsis_m) : "—"}
                </span>
              </div>
              <span class="h-3 w-px bg-white/[0.12]" aria-hidden="true"></span>
              <div class="flex items-baseline gap-1.5">
                <span class="text-[9.5px] font-semibold uppercase tracking-[0.12em] text-zinc-500">INC</span>
                <span class="tabular-mono font-semibold text-zinc-100 whitespace-nowrap">
                  {vessel ? `${(vessel.inc_deg || vessel.inclination_deg || 0).toFixed(1)}°` : "—"}
                </span>
              </div>
              <span class="h-3 w-px bg-white/[0.12]" aria-hidden="true"></span>
              <div class="flex items-baseline gap-1.5">
                <span class="text-[9.5px] font-semibold uppercase tracking-[0.12em] text-zinc-500">HDG</span>
                <span class="tabular-mono font-semibold text-zinc-100 whitespace-nowrap">
                  {vessel ? formatHeading(vessel.heading_deg) : "—"}
                </span>
              </div>
            </div>
          {/if}
        </div>

        <!-- CENTER ZONE: Prominent Current-Phase Readout + Hero T+/T- Clock + Mission Title -->
        <div class="flex flex-col items-center justify-end text-center gap-1.5 pb-0.5">
          <div class="inline-flex items-center gap-2 px-3 py-1 rounded-full border border-white/[0.10] bg-white/[0.04] backdrop-blur-xs">
            <span
              class="h-1.5 w-1.5 rounded-full shrink-0 {activeRun?.status === 'HANDOVER'
                ? 'bg-amber-400 shadow-[0_0_8px_rgba(245,158,11,0.9)]'
                : telemetry.connected
                  ? 'bg-sky-400 shadow-[0_0_8px_rgba(56,189,248,0.85)]'
                  : 'bg-zinc-600'}"
            ></span>
            <span class="text-[11px] font-semibold uppercase tracking-[0.14em] text-zinc-100">
              {phaseCallout}
            </span>
          </div>

          <div
            class="tabular-mono font-bold leading-none tracking-[0.04em] text-white"
            style="font-size: clamp(34px, 3.8vw, 52px); text-shadow: 0 2px 28px rgba(0,0,0,0.95), 0 0 24px rgba(255,255,255,0.08);"
          >
            <span class="text-zinc-400 font-medium mr-1.5">{clockParts.sign}</span><span>{clockParts.digits}</span>
          </div>

          <div class="flex items-center justify-center gap-2 text-[11px] font-medium uppercase tracking-[0.18em] text-zinc-400">
            <span>{missionTitle}</span>
            {#if vessel?.next_orbit}
              <span class="text-zinc-600">·</span>
              <span class="text-sky-300 tracking-[0.12em]">Encounter {vessel.next_orbit.body}</span>
            {/if}
          </div>
        </div>

        <!-- RIGHT ZONE: LIVE Telemetry Pulse + [Photo] Shutter + Stage/Propellant/Throttle/G-Load -->
        <div class="flex flex-col items-stretch lg:items-end justify-end gap-2.5">
          <!-- Top Ops Strip: LIVE Pulse + [Photo] Shutter + Gallery Trigger -->
          <div class="flex items-center justify-between lg:justify-end gap-2.5">
            <!-- Subtle LIVE Telemetry Pulse -->
            <div
              class="inline-flex items-center gap-2 h-8 px-2.5 rounded-md border border-white/[0.08] bg-white/[0.03] tabular-mono text-[10.5px]"
              title={telemetry.connected ? "Live kRPC telemetry stream" : "Telemetry offline"}
            >
              <span class="relative flex h-2 w-2 shrink-0">
                {#if telemetry.connected}
                  <span
                    class="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-60"
                  ></span>
                  <span class="relative inline-flex rounded-full h-2 w-2 bg-emerald-400"></span>
                {:else}
                  <span class="relative inline-flex rounded-full h-2 w-2 bg-zinc-600"></span>
                {/if}
              </span>
              <span class="font-semibold uppercase tracking-[0.14em] {telemetry.connected ? 'text-emerald-300' : 'text-zinc-500'}">
                {telemetry.connected ? "Live" : "Offline"}
              </span>
              {#if telemetry.connected}
                <span class="text-zinc-600">·</span>
                <span class="text-zinc-400">{mcStore.liveCadenceHz || 20} Hz</span>
              {/if}
            </div>

            <!-- Photo Shutter Button -->
            <button
              type="button"
              disabled={!canCapture || mcStore.photoCapturing}
              onclick={() => mcStore.takePhoto({ label: "broadcast", hide_ui: true, scale: 1 })}
              title={canCapture
                ? "Capture HUD-free screenshot (staged PNG, zero mid-flight encoding)"
                : "Photo capture requires KSP in Flight scene"}
              class="inline-flex items-center gap-1.5 h-8 px-3 rounded-md border text-[11.5px] font-medium transition-all cursor-pointer whitespace-nowrap {canCapture
                ? 'border-white/25 bg-white/[0.10] text-white hover:bg-white/[0.18] hover:border-white/40 active:scale-[0.98]'
                : 'border-white/[0.08] bg-white/[0.02] text-zinc-500 opacity-60 cursor-not-allowed'}"
            >
              {#if mcStore.photoCapturing}
                <Loader2 class="h-3.5 w-3.5 animate-spin" />
              {:else}
                <Camera class="h-3.5 w-3.5" />
              {/if}
              <span>Photo</span>
              {#if mcStore.photos.length > 0}
                <span class="inline-flex items-center justify-center min-w-[17px] h-[17px] px-1 rounded-full bg-white/15 tabular-mono text-[10px] text-zinc-100">
                  {mcStore.photos.length}
                </span>
              {/if}
            </button>

            <!-- Compact photo_ops Drawer Toggle -->
            {#if !minimalHud}
              <button
                type="button"
                onclick={() => {
                  photoDrawerOpen = !photoDrawerOpen;
                  if (photoDrawerOpen) void mcStore.refreshPhotos(mcStore.photosScope);
                }}
                title="Open photo_ops gallery"
                aria-label="Open photo_ops gallery"
                aria-pressed={photoDrawerOpen}
                class="relative inline-flex items-center justify-center h-8 w-8 rounded-md border transition-colors cursor-pointer {photoDrawerOpen
                  ? 'border-sky-400/60 bg-sky-500/20 text-sky-200'
                  : 'border-white/[0.10] bg-white/[0.04] text-zinc-300 hover:text-white hover:border-white/25'}"
              >
                <Image class="h-3.5 w-3.5" />
                {#if mcStore.photosTotalStagedCount > 0}
                  <span
                    class="absolute -top-0.5 -right-0.5 h-2 w-2 rounded-full bg-amber-400 ring-2 ring-zinc-950"
                  ></span>
                {/if}
              </button>
            {/if}
          </div>

          <!-- Vehicle Attitude Silhouette + Precision Stage Propellant / Throttle / G-Load Bars -->
          {#if !minimalHud}
            <div class="w-full max-w-[360px] flex items-center gap-3.5">
              <!-- Rotating Rocket Attitude Reticle -->
              <div
                class="w-[62px] h-[62px] rounded-full border border-white/[0.12] flex items-center justify-center shrink-0"
                style="background: radial-gradient(circle, rgba(255,255,255,0.06) 0%, rgba(9,9,11,0.75) 75%);"
                title={vessel ? `Pitch ${vessel.pitch_deg >= 0 ? "+" : ""}${vessel.pitch_deg.toFixed(1)}°` : "Attitude"}
              >
                <svg viewBox="-36 -36 72 72" width="56" height="56" aria-hidden="true">
                  <line x1="-26" y1="0" x2="26" y2="0" stroke="rgba(255,255,255,0.20)" stroke-dasharray="2 2" />
                  <line x1="0" y1="-26" x2="0" y2="26" stroke="rgba(255,255,255,0.12)" />
                  <g transform="rotate({90 - (vessel?.pitch_deg ?? 90)})">
                    {#if (vessel?.throttle ?? 0) > 0.02}
                      <polygon
                        points="-4.5,14 4.5,14 0,{18 + Math.round((vessel?.throttle ?? 0) * 15)}"
                        fill="#38bdf8"
                        opacity="0.45"
                      />
                      <polygon
                        points="-3,14 3,14 0,{16 + Math.round((vessel?.throttle ?? 0) * 12)}"
                        fill="#e0f2fe"
                        opacity="0.95"
                      />
                    {/if}
                    <path d="M 0 -22 L 4.5 -10 L 4.5 14 L -4.5 14 L -4.5 -10 Z" fill="#fafafa" />
                    <polygon points="-4.5,8 -9.5,16 -4.5,15" fill="#a1a1aa" />
                    <polygon points="4.5,8 9.5,16 4.5,15" fill="#a1a1aa" />
                  </g>
                </svg>
              </div>

              <!-- Propellant / Throttle / G-Load Bars + Stage Line -->
              <div class="min-w-0 flex-1 flex flex-col gap-1.5">
                <div class="flex items-baseline justify-between gap-2 text-[10.5px]">
                  <span class="font-semibold uppercase tracking-[0.10em] text-zinc-200 whitespace-nowrap">
                    {vessel ? `Stage ${vessel.current_stage}` : "Vehicle Standby"}
                  </span>
                  <span class="tabular-mono text-zinc-400 whitespace-nowrap">
                    {#if vessel && vessel.stage_dv_ms !== null}
                      Δv {Math.round(vessel.stage_dv_ms).toLocaleString()} m/s{#if vessel.local_twr !== null} · TWR {vessel.local_twr.toFixed(2)}{/if}
                    {:else if vessel}
                      Pitch {vessel.pitch_deg >= 0 ? "+" : ""}{vessel.pitch_deg.toFixed(1)}°
                    {:else}
                      —
                    {/if}
                  </span>
                </div>

                <!-- Throttle -->
                <div class="grid grid-cols-[78px_1fr_38px] items-center gap-2 text-[10px]">
                  <span class="font-semibold uppercase tracking-[0.10em] text-zinc-400">Throttle</span>
                  <div class="h-[4px] rounded-full bg-white/[0.10] overflow-hidden">
                    <div
                      class="h-full rounded-full bg-gradient-to-r from-emerald-400 to-emerald-200 transition-[width] duration-75"
                      style="width: {throttlePct}%; box-shadow: 0 0 8px rgba(52,211,153,0.45);"
                    ></div>
                  </div>
                  <span class="tabular-mono text-right text-zinc-100">{throttlePct}%</span>
                </div>

                <!-- Primary Propellant -->
                <div class="grid grid-cols-[78px_1fr_38px] items-center gap-2 text-[10px]">
                  <span class="font-semibold uppercase tracking-[0.10em] text-zinc-400 truncate" title={primaryProp.label}>
                    {primaryProp.label}
                  </span>
                  <div class="h-[4px] rounded-full bg-white/[0.10] overflow-hidden">
                    <div
                      class="h-full rounded-full transition-[width] duration-150 {primaryProp.pct <= 5
                        ? 'bg-red-400'
                        : primaryProp.pct <= 15
                          ? 'bg-amber-400'
                          : 'bg-gradient-to-r from-zinc-300 to-white'}"
                      style="width: {primaryProp.pct.toFixed(1)}%;"
                    ></div>
                  </div>
                  <span class="tabular-mono text-right text-zinc-100">{Math.round(primaryProp.pct)}%</span>
                </div>

                <!-- G-Load -->
                <div class="grid grid-cols-[78px_1fr_38px] items-center gap-2 text-[10px]">
                  <span class="font-semibold uppercase tracking-[0.10em] text-zinc-400">G-Load</span>
                  <div class="h-[4px] rounded-full bg-white/[0.10] overflow-hidden">
                    <div
                      class="h-full rounded-full transition-[width] duration-100 {gLoad >= 5.0
                        ? 'bg-red-400'
                        : gLoad >= 3.5
                          ? 'bg-amber-400'
                          : 'bg-gradient-to-r from-sky-400 to-cyan-200'}"
                      style="width: {gLoadPct.toFixed(1)}%;"
                    ></div>
                  </div>
                  <span class="tabular-mono text-right text-zinc-100">{gLoad.toFixed(1)}g</span>
                </div>
              </div>
            </div>
          {/if}
        </div>
      </div>

      <!-- FULL-WIDTH SPACEX-STYLE BOTTOM TRAJECTORY / MILESTONE RAIL -->
      {#if !minimalHud && railModel.nodes.length > 0}
        <div class="pt-3 border-t border-white/[0.08]" aria-label="Mission trajectory milestones">
          <div class="flex items-center gap-3">
            {#if railModel.hiddenBefore > 0}
              <span class="shrink-0 tabular-mono text-[10px] uppercase tracking-[0.1em] text-zinc-500">
                +{railModel.hiddenBefore} Done
              </span>
            {/if}

            <div class="relative flex-1 min-w-0">
              <!-- Continuous horizontal trajectory track anchored behind node dots -->
              {#if railModel.nodes.length > 1}
                <div
                  class="pointer-events-none absolute top-[6px] h-[2px] rounded-full bg-white/[0.12]"
                  style="left: {100 / (railModel.nodes.length * 2)}%; right: {100 / (railModel.nodes.length * 2)}%;"
                  aria-hidden="true"
                >
                  <div
                    class="h-full rounded-full bg-gradient-to-r from-white/75 via-sky-300 to-cyan-200 transition-[width] duration-300"
                    style="width: {railModel.progressPct.toFixed(1)}%; box-shadow: 0 0 10px rgba(56,189,248,0.65);"
                  ></div>
                </div>
              {/if}

              <!-- Evenly spaced milestone columns (max 5 visible -> full titles never clip) -->
              <div
                class="relative grid gap-3"
                style="grid-template-columns: repeat({railModel.nodes.length}, minmax(0, 1fr));"
              >
                {#each railModel.nodes as node (node.key)}
                  <div class="flex flex-col items-center text-center gap-1.5 px-1">
                    <div class="relative h-3.5 w-3.5 flex items-center justify-center">
                      {#if node.state === "active"}
                        <span
                          class="animate-ping absolute inline-flex h-4 w-4 rounded-full bg-sky-400/50"
                        ></span>
                        <span
                          class="relative inline-flex h-3 w-3 rounded-full bg-white border-2 border-sky-300 shadow-[0_0_12px_rgba(56,189,248,0.95)]"
                        ></span>
                      {:else if node.state === "passed"}
                        <span class="h-2.5 w-2.5 rounded-full bg-zinc-200 border border-white/60"></span>
                      {:else}
                        <span class="h-2.5 w-2.5 rounded-full bg-zinc-950 border border-zinc-500"></span>
                      {/if}
                    </div>
                    <span
                      class="text-[11px] leading-tight tracking-[0.03em] {node.state === 'active'
                        ? 'font-semibold text-white'
                        : node.state === 'passed'
                          ? 'font-medium text-zinc-400'
                          : 'font-normal text-zinc-500'}"
                    >
                      {node.label}
                    </span>
                  </div>
                {/each}
              </div>
            </div>

            {#if railModel.hiddenAfter > 0 || railModel.stepCounter}
              <div class="shrink-0 flex flex-col items-end gap-0.5 tabular-mono text-[10px] uppercase tracking-[0.1em]">
                {#if railModel.hiddenAfter > 0}
                  <span class="text-zinc-500">+{railModel.hiddenAfter} Next</span>
                {/if}
                {#if railModel.stepCounter}
                  <span class="text-zinc-400">{railModel.stepCounter}</span>
                {/if}
              </div>
            {/if}
          </div>
        </div>
      {/if}
    </div>
  </div>
</div>
