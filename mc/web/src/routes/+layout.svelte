<script lang="ts">
  import "../app.css";
  import type { Snippet } from "svelte";
  import { goto } from "$app/navigation";
  import { page } from "$app/state";
  import BrandMark from "$lib/components/BrandMark.svelte";
  import CapComPanel from "$lib/components/CapComPanel.svelte";
  import PhotoLightboxModal from "$lib/components/mission/PhotoLightboxModal.svelte";
  import { capcomStore, DRAWER_MAX_WIDTH, DRAWER_MIN_WIDTH } from "$lib/stores/capcom.svelte";
  import { mcStore } from "$lib/stores/mc.svelte";
  import { Camera, Loader2, Maximize2, Minimize2, Terminal, X } from "lucide-svelte";

  interface Props {
    children: Snippet;
  }

  let { children }: Props = $props();

  $effect(() => {
    mcStore.connect();
    return () => {
      mcStore.disconnect();
    };
  });

  const navItems = [
    { href: "/", label: "Mission Control", showHandoverDot: true },
    { href: "/studio", label: "Craft Studio", showHandoverDot: false },
    { href: "/flights", label: "Flight Replay", showHandoverDot: false },
  ] as const;

  function isActiveRoute(href: string, pathname: string): boolean {
    if (href === "/") return pathname === "/";
    return pathname === href || pathname.startsWith(`${href}/`);
  }

  const sceneDisplayMap: Record<string, string> = {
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

  const pathname = $derived(page.url.pathname);
  const isMissionControlRoute = $derived(pathname === "/");
  const showDrawer = $derived(!isMissionControlRoute && capcomStore.drawerOpen);
  const capcomActive = $derived(
    isMissionControlRoute
      ? capcomStore.mcPaneMode === "capcom" || capcomStore.mcPaneMode === "split"
      : capcomStore.drawerOpen,
  );
  const handoverCount = $derived(mcStore.handoverRuns.length);
  const kspConnected = $derived(mcStore.displayTelemetry.connected);
  const activeVessel = $derived(mcStore.displayTelemetry.vessel);
  const sceneLabel = $derived(
    sceneDisplayMap[mcStore.displayTelemetry.scene] ?? mcStore.displayTelemetry.scene.replaceAll("_", " ")
  );
  const canTakePhoto = $derived(kspConnected && mcStore.displayTelemetry.scene === "flight");

  // Brief shutter flash feedback when POST /api/photo succeeds
  let shutterFlashOn = $state<boolean>(false);
  let lastFlashSeq = mcStore.photoFlashSeq;
  $effect(() => {
    const seq = mcStore.photoFlashSeq;
    if (seq !== lastFlashSeq) {
      lastFlashSeq = seq;
      shutterFlashOn = true;
      const t = setTimeout(() => {
        shutterFlashOn = false;
      }, 130);
      return () => clearTimeout(t);
    }
  });

  function handleBroadcastButton() {
    if (isMissionControlRoute) {
      mcStore.toggleBroadcastMode();
    } else {
      mcStore.setBroadcastMode(true);
      void goto("/");
    }
  }

  // Resizable drawer drag state
  let resizingDrawer = $state<boolean>(false);
  let dragStartX = 0;
  let dragStartWidth = 0;

  function handleDrawerResizeDown(e: PointerEvent) {
    e.preventDefault();
    const target = e.currentTarget as HTMLElement | null;
    target?.setPointerCapture(e.pointerId);
    resizingDrawer = true;
    dragStartX = e.clientX;
    dragStartWidth = capcomStore.drawerWidth;
  }

  function handleDrawerResizeMove(e: PointerEvent) {
    if (!resizingDrawer) return;
    const delta = dragStartX - e.clientX;
    const maxAllowed = Math.min(DRAWER_MAX_WIDTH, Math.max(DRAWER_MIN_WIDTH, window.innerWidth - 320));
    const nextWidth = Math.max(DRAWER_MIN_WIDTH, Math.min(maxAllowed, dragStartWidth + delta));
    capcomStore.setDrawerWidth(nextWidth);
  }

  function handleDrawerResizeUp(e: PointerEvent) {
    if (!resizingDrawer) return;
    resizingDrawer = false;
    const target = e.currentTarget as HTMLElement | null;
    if (target?.hasPointerCapture(e.pointerId)) {
      target.releasePointerCapture(e.pointerId);
    }
  }

  function handleLayoutKeydown(e: KeyboardEvent) {
    if (e.ctrlKey && !e.altKey && !e.metaKey && (e.code === "Backquote" || e.key === "`")) {
      e.preventDefault();
      e.stopPropagation();
      capcomStore.toggleForRoute(pathname);
    }
  }
</script>

<svelte:window onkeydown={handleLayoutKeydown} />

<div class="h-screen w-screen flex flex-col overflow-hidden bg-background text-foreground">
  <header
    class="h-14 shrink-0 border-b border-border bg-background px-5 flex items-center justify-between gap-4"
  >
    <div class="flex items-center gap-6 min-w-0">
      <a
        href="/"
        class="inline-flex items-center shrink-0 text-foreground hover:opacity-90 transition-opacity focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring rounded-sm"
        aria-label="OOPS Mission Control"
      >
        <BrandMark />
      </a>

      <nav class="flex items-center gap-1" aria-label="Primary">
        {#each navItems as item (item.href)}
          {@const active = isActiveRoute(item.href, pathname)}
          <a
            href={item.href}
            class="inline-flex items-center gap-2 h-8 px-3 rounded-md text-[13.5px] font-medium transition-colors whitespace-nowrap {active
              ? 'bg-secondary text-foreground border border-border'
              : 'text-muted-foreground hover:text-foreground hover:bg-secondary/60 border border-transparent'}"
            aria-current={active ? "page" : undefined}
          >
            <span>{item.label}</span>
            {#if item.showHandoverDot && handoverCount > 0}
              <span
                class="h-1.5 w-1.5 rounded-full bg-[var(--status-warn)] shrink-0"
                title="{handoverCount} run awaiting handover"
              ></span>
            {/if}
          </a>
        {/each}
      </nav>
    </div>

    <div class="flex items-center gap-2.5 shrink-0">
      {#if handoverCount > 0 && pathname !== "/"}
        <a
          href="/"
          class="inline-flex items-center gap-2 h-8 px-2.5 rounded-md border border-[color:var(--status-warn-border)] bg-[color:var(--status-warn-bg)] text-amber-200 text-[12.5px] font-medium hover:bg-amber-500/20 transition-colors whitespace-nowrap"
          title="Jump to Mission Control handover"
        >
          <span class="h-2 w-2 rounded-full bg-[var(--status-warn)]"></span>
          <span>{handoverCount} Handover</span>
        </a>
      {/if}

      <button
        type="button"
        disabled={!canTakePhoto || mcStore.photoCapturing}
        onclick={() => mcStore.takePhoto({ hide_ui: true, scale: 1 })}
        title={canTakePhoto
          ? "Capture HUD-free KSP screenshot (POST /api/photo — staged PNG, WebP deferred)"
          : "Live photo capture requires KSP in Flight scene"}
        class="inline-flex items-center gap-1.5 h-8 px-2.5 rounded-md border text-[12.5px] font-medium transition-colors whitespace-nowrap {canTakePhoto
          ? 'bg-card border-border text-foreground hover:bg-secondary hover:border-zinc-500 cursor-pointer'
          : 'bg-card border-border text-muted-foreground opacity-55 cursor-not-allowed'}"
      >
        {#if mcStore.photoCapturing}
          <Loader2 class="h-3.5 w-3.5 shrink-0 animate-spin" />
        {:else}
          <Camera class="h-3.5 w-3.5 shrink-0" />
        {/if}
        <span>Photo</span>
        {#if mcStore.photos.length > 0}
          <span class="inline-flex items-center justify-center min-w-[17px] h-[17px] px-1 rounded-full bg-white/10 tabular-mono text-[10.5px]">
            {mcStore.photos.length}
          </span>
        {/if}
      </button>

      <button
        type="button"
        onclick={handleBroadcastButton}
        aria-pressed={isMissionControlRoute && mcStore.broadcastMode}
        title="Toggle full-screen Broadcast Mode (B)"
        class="inline-flex items-center gap-1.5 h-8 px-2.5 rounded-md border text-[12.5px] font-medium transition-colors whitespace-nowrap cursor-pointer {isMissionControlRoute && mcStore.broadcastMode
          ? 'border-sky-400/60 bg-sky-500/20 text-sky-100'
          : 'border-sky-500/35 bg-sky-500/10 text-sky-200 hover:bg-sky-500/20 hover:border-sky-400/60'}"
      >
        {#if isMissionControlRoute && mcStore.broadcastMode}
          <Minimize2 class="h-3.5 w-3.5 shrink-0" />
        {:else}
          <Maximize2 class="h-3.5 w-3.5 shrink-0" />
        {/if}
        <span>Broadcast</span>
      </button>

      <button
        type="button"
        onclick={() => capcomStore.toggleForRoute(pathname)}
        aria-pressed={capcomActive}
        title={isMissionControlRoute
          ? "Toggle CapCom terminal in Mission Control (Ctrl+`)"
          : "Toggle CapCom terminal drawer (Ctrl+`)"}
        class="inline-flex items-center gap-2 h-8 px-2.5 rounded-md border text-[12.5px] font-medium transition-colors whitespace-nowrap cursor-pointer {capcomActive
          ? 'bg-secondary border-zinc-600 text-foreground'
          : 'bg-card border-border text-muted-foreground hover:text-foreground hover:bg-secondary/60'}"
      >
        <Terminal class="h-3.5 w-3.5 shrink-0" />
        <span>CapCom</span>
        {#if capcomStore.connected && capcomStore.alive}
          <span class="h-1.5 w-1.5 rounded-full bg-[var(--status-go)] shrink-0"></span>
        {/if}
      </button>

      <div
        class="inline-flex items-center gap-2 h-8 px-3 rounded-md border border-border bg-card text-[12.5px] whitespace-nowrap max-w-[360px]"
        title={kspConnected
          ? `kRPC live · scene: ${sceneLabel}`
          : "kRPC offline — showing save snapshot"}
      >
        {#if kspConnected}
          <span class="h-2 w-2 rounded-full bg-[var(--status-go)] shrink-0"></span>
          <span class="tabular-mono text-[12px] font-medium text-foreground">KSP Live</span>
          {#if activeVessel}
            <span class="text-border">·</span>
            <span class="text-foreground truncate">{activeVessel.name}</span>
            <span class="text-border">·</span>
            <span class="text-muted-foreground truncate">{activeVessel.body}</span>
          {:else if sceneLabel && sceneLabel !== "offline"}
            <span class="text-border">·</span>
            <span class="text-muted-foreground truncate">{sceneLabel}</span>
          {/if}
        {:else}
          <span class="h-2 w-2 rounded-full bg-zinc-600 shrink-0"></span>
          <span class="tabular-mono text-[12px] text-muted-foreground">KSP Offline</span>
          <span class="text-border">·</span>
          <span class="text-muted-foreground">Save Mode</span>
        {/if}
      </div>
    </div>
  </header>

  <div class="flex-1 min-h-0 flex overflow-hidden {resizingDrawer ? 'select-none' : ''}">
    <div class="flex-1 min-w-0 min-h-0 flex flex-col overflow-hidden">
      {@render children()}
    </div>

    {#if showDrawer}
      <div
        role="separator"
        aria-orientation="vertical"
        aria-label="Resize CapCom drawer"
        tabindex="-1"
        onpointerdown={handleDrawerResizeDown}
        onpointermove={handleDrawerResizeMove}
        onpointerup={handleDrawerResizeUp}
        onpointercancel={handleDrawerResizeUp}
        class="w-1.5 shrink-0 cursor-col-resize border-l border-border bg-background hover:bg-zinc-600/50 transition-colors {resizingDrawer
          ? 'bg-zinc-500/70'
          : ''}"
      ></div>
      <aside
        aria-label="CapCom terminal drawer"
        class="shrink-0 h-full min-h-0 flex flex-col bg-background overflow-hidden max-w-[calc(100vw-280px)]"
        style="width: {capcomStore.drawerWidth}px;"
      >
        <CapComPanel onclose={() => capcomStore.setDrawerOpen(false)} />
      </aside>
    {/if}
  </div>

  <!-- Tactile Photo Shutter Flash -->
  <div
    class="pointer-events-none fixed inset-0 z-[70] bg-white transition-opacity duration-100 {shutterFlashOn
      ? 'opacity-35'
      : 'opacity-0'}"
    aria-hidden="true"
  ></div>

  <!-- Shared Photo Ops Lightbox Modal -->
  <PhotoLightboxModal />

  {#if mcStore.toasts.length > 0}
    <div
      class="fixed bottom-4 left-1/2 -translate-x-1/2 z-[60] flex flex-col gap-2 pointer-events-none max-w-[92vw]"
      aria-live="polite"
    >
      {#each mcStore.toasts as t (t.id)}
        <div
          class="pointer-events-auto flex items-center gap-3 px-3.5 py-2.5 rounded-md border bg-popover text-foreground text-[13px] shadow-2xl {t.variant === 'danger'
            ? 'border-[color:var(--status-danger-border)]'
            : t.variant === 'warn'
              ? 'border-[color:var(--status-warn-border)]'
              : t.variant === 'go'
                ? 'border-[color:var(--status-go-border)]'
                : 'border-border'}"
        >
          <span
            class="h-2 w-2 rounded-full shrink-0 {t.variant === 'danger'
              ? 'bg-[var(--status-danger)]'
              : t.variant === 'warn'
                ? 'bg-[var(--status-warn)]'
                : t.variant === 'go'
                  ? 'bg-[var(--status-go)]'
                  : 'bg-zinc-400'}"
          ></span>
          <span class="leading-snug">{t.message}</span>
          <button
            type="button"
            class="ml-1 text-muted-foreground hover:text-foreground cursor-pointer p-0.5 rounded-sm"
            onclick={() => mcStore.dismissToast(t.id)}
            aria-label="Dismiss notification"
          >
            <X class="h-3.5 w-3.5" />
          </button>
        </div>
      {/each}
    </div>
  {/if}
</div>
