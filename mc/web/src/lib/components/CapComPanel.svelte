<script lang="ts">
  import type { Snippet } from "svelte";
  import { capcomStore } from "$lib/stores/capcom.svelte";
  import { Eraser, RotateCw, Terminal, X } from "lucide-svelte";

  interface Props {
    leftSlot?: Snippet;
    onclose?: () => void;
    compact?: boolean;
  }

  let { leftSlot, onclose, compact = false }: Props = $props();

  let slotEl = $state<HTMLDivElement | null>(null);

  $effect(() => {
    const el = slotEl;
    if (!el) return;
    capcomStore.attach(el);
    return () => {
      capcomStore.detach(el);
    };
  });

  const statusDotClass = $derived(
    capcomStore.connected && capcomStore.alive
      ? "bg-[var(--status-go)]"
      : capcomStore.connected
        ? "bg-[var(--status-warn)]"
        : "bg-zinc-600",
  );

  const statusTitle = $derived(
    capcomStore.connected && capcomStore.alive
      ? `Connected · ${capcomStore.shell} (PID ${capcomStore.pid ?? "—"}, ${capcomStore.cols}×${capcomStore.rows})`
      : capcomStore.connected
        ? `Shell exited${capcomStore.exitCode !== null ? ` (code ${capcomStore.exitCode})` : ""} — click Restart`
        : "Reconnecting to CapCom PTY...",
  );
</script>

<div class="flex-1 min-h-0 min-w-0 flex flex-col bg-background overflow-hidden">
  <!-- Compact Monochrome Header Bar -->
  <div
    class="h-11 shrink-0 px-3 border-b border-[color:var(--border-subtle)] bg-card flex items-center justify-between gap-2"
  >
    <div class="flex items-center gap-2.5 min-w-0">
      {#if leftSlot}
        {@render leftSlot()}
      {/if}

      <div class="flex items-center gap-2 min-w-0" title={statusTitle}>
        <span class="h-2 w-2 rounded-full shrink-0 {statusDotClass}"></span>
        <span
          class="tabular-mono text-[11.5px] font-semibold uppercase tracking-[0.06em] text-foreground whitespace-nowrap truncate"
        >
          CAPCOM · {capcomStore.shellName}
        </span>
        {#if capcomStore.connected && !capcomStore.alive}
          <span
            class="tabular-mono text-[10.5px] px-1.5 py-0.5 rounded-xs border border-[color:var(--status-warn-border)] bg-[color:var(--status-warn-bg)] text-amber-200 whitespace-nowrap"
          >
            exited{capcomStore.exitCode !== null ? ` (${capcomStore.exitCode})` : ""}
          </span>
        {:else if !capcomStore.connected}
          <span class="tabular-mono text-[11px] text-muted-foreground whitespace-nowrap">
            connecting…
          </span>
        {/if}
      </div>
    </div>

    <div class="flex items-center gap-1.5 shrink-0">
      <button
        type="button"
        onclick={() => capcomStore.launchAgy()}
        disabled={!capcomStore.connected || !capcomStore.alive}
        title="Run agy in CapCom terminal"
        class="inline-flex items-center gap-1.5 h-7 px-2 rounded-sm border border-border bg-background text-[11.5px] font-medium tabular-mono text-foreground hover:bg-secondary hover:border-zinc-600 disabled:opacity-45 disabled:pointer-events-none transition-colors cursor-pointer"
      >
        <Terminal class="h-3 w-3 text-muted-foreground" />
        <span>agy</span>
      </button>

      <button
        type="button"
        onclick={() => capcomStore.clear()}
        title="Clear terminal viewport"
        aria-label="Clear terminal"
        class="inline-flex items-center gap-1 h-7 px-2 rounded-sm border border-border bg-transparent text-[11.5px] font-medium text-muted-foreground hover:text-foreground hover:bg-secondary transition-colors cursor-pointer"
      >
        <Eraser class="h-3 w-3" />
        {#if !compact}
          <span>Clear</span>
        {/if}
      </button>

      <button
        type="button"
        onclick={() => void capcomStore.restart()}
        title="Restart PTY shell session"
        aria-label="Restart terminal"
        class="inline-flex items-center gap-1 h-7 px-2 rounded-sm border border-border bg-transparent text-[11.5px] font-medium text-muted-foreground hover:text-foreground hover:bg-secondary transition-colors cursor-pointer"
      >
        <RotateCw class="h-3 w-3" />
        {#if !compact}
          <span>Restart</span>
        {/if}
      </button>

      {#if onclose}
        <button
          type="button"
          onclick={onclose}
          title="Close CapCom drawer (Ctrl+`)"
          aria-label="Close CapCom"
          class="inline-flex items-center justify-center h-7 w-7 rounded-sm border border-transparent text-muted-foreground hover:text-foreground hover:bg-secondary transition-colors cursor-pointer"
        >
          <X class="h-3.5 w-3.5" />
        </button>
      {/if}
    </div>
  </div>

  <!-- Persistent Singleton xterm Mount Slot -->
  <div
    bind:this={slotEl}
    data-capcom-terminal="1"
    role="region"
    aria-label="CapCom interactive terminal"
    class="flex-1 min-h-0 w-full bg-[#09090b] px-2.5 py-2 overflow-hidden cursor-text"
    onpointerdown={() => capcomStore.focus()}
  ></div>
</div>
