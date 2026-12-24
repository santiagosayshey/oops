<script lang="ts">
  import type { Snippet } from "svelte";
  import { mcStore } from "$lib/stores/mc.svelte";
  import type { PhotoItem, PhotoQueryScope } from "$lib/types/mc";
  import { Archive, Camera, Image, Loader2, RefreshCw } from "lucide-svelte";

  interface Props {
    leftSlot?: Snippet;
  }

  let { leftSlot }: Props = $props();

  type SourceFilter = "all" | "scripted" | "manual";

  let sourceFilter = $state<SourceFilter>("all");
  let labelInput = $state<string>("");
  let scaleValue = $state<number>(1);

  const canCapture = $derived(
    mcStore.displayTelemetry.connected && mcStore.displayTelemetry.scene === "flight",
  );

  // Refresh gallery on mount and when scope changes
  $effect(() => {
    void mcStore.refreshPhotos(mcStore.photosScope);
  });

  const filteredPhotos = $derived.by<PhotoItem[]>(() => {
    const list = mcStore.photos;
    if (sourceFilter === "all") return list;
    return list.filter((p) => p.source === sourceFilter);
  });

  async function handleCapture() {
    const lbl = labelInput.trim();
    const res = await mcStore.takePhoto({
      label: lbl || undefined,
      hide_ui: true,
      scale: scaleValue,
    });
    if (res.ok) {
      labelInput = "";
    }
  }

  function setScope(next: PhotoQueryScope) {
    void mcStore.refreshPhotos(next);
  }

  function formatAltShort(m: number | null): string {
    if (m === null || !Number.isFinite(m)) return "";
    if (Math.abs(m) >= 1_000_000) return `${(m / 1_000_000).toFixed(1)} Mm`;
    if (Math.abs(m) >= 1000) return `${(m / 1000).toFixed(1)} km`;
    return `${Math.round(m)} m`;
  }

  function formatSizeShort(bytes: number): string {
    if (!Number.isFinite(bytes) || bytes <= 0) return "";
    if (bytes >= 1_048_576) return `${(bytes / 1_048_576).toFixed(1)} MB`;
    return `${Math.round(bytes / 1024)} KB`;
  }

  function formatTimeAgo(epochSec: number): string {
    if (!epochSec) return "";
    const diff = Math.max(0, Math.floor(Date.now() / 1000 - epochSec));
    if (diff < 60) return `${diff}s ago`;
    if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
    if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
    return new Date(epochSec * 1000).toLocaleDateString();
  }
</script>

<div class="flex-1 min-w-0 min-h-0 flex flex-col bg-background overflow-hidden">
  <!-- Top Console Toolbar -->
  <div
    class="h-11 shrink-0 px-3 border-b border-[color:var(--border-subtle)] bg-card flex items-center justify-between gap-2 overflow-x-auto"
  >
    <div class="flex items-center gap-2.5 min-w-0 shrink-0">
      {#if leftSlot}
        {@render leftSlot()}
      {:else}
        <span class="text-[11.5px] font-semibold uppercase tracking-[0.07em] text-muted-foreground">
          photo_ops
        </span>
      {/if}
      <span class="tabular-mono text-[11px] text-muted-foreground whitespace-nowrap">
        {filteredPhotos.length} shot{filteredPhotos.length === 1 ? "" : "s"}
        {#if mcStore.photosStagedCount > 0}
          <span class="text-amber-300 ml-1">· {mcStore.photosStagedCount} staged PNG</span>
        {/if}
      </span>
    </div>

    <div class="flex items-center gap-1.5 shrink-0">
      {#if mcStore.photosTotalStagedCount > 0}
        <button
          type="button"
          disabled={mcStore.photoArchiving}
          onclick={() => mcStore.archivePhotos("all")}
          title="Convert deferred staged PNGs in oops_tmp/ to lossless WebP now"
          class="inline-flex items-center gap-1.5 h-7 px-2.5 rounded-sm border border-[color:var(--status-warn-border)] bg-[color:var(--status-warn-bg)] text-amber-200 text-[11px] font-medium hover:bg-amber-500/20 disabled:opacity-50 cursor-pointer whitespace-nowrap"
        >
          {#if mcStore.photoArchiving}
            <Loader2 class="h-3 w-3 animate-spin" />
            <span>Archiving…</span>
          {:else}
            <Archive class="h-3 w-3" />
            <span>Archive WebP ({mcStore.photosTotalStagedCount})</span>
          {/if}
        </button>
      {/if}

      <button
        type="button"
        disabled={mcStore.photosLoading}
        onclick={() => mcStore.refreshPhotos(mcStore.photosScope)}
        title="Refresh photo_ops gallery"
        class="inline-flex items-center gap-1 h-7 px-2 rounded-sm border border-border bg-background text-[11px] text-muted-foreground hover:text-foreground hover:bg-secondary cursor-pointer"
      >
        <RefreshCw class="h-3 w-3 {mcStore.photosLoading ? 'animate-spin' : ''}" />
        <span>Refresh</span>
      </button>
    </div>
  </div>

  <!-- Filter & Inline Manual Shutter Controls -->
  <div
    class="px-3 py-2 border-b border-[color:var(--border-subtle)] bg-card/50 flex flex-wrap items-center justify-between gap-2 shrink-0"
  >
    <div class="flex flex-wrap items-center gap-2">
      <!-- Scope filter -->
      <div
        class="inline-flex items-center rounded-sm border border-border bg-background p-0.5"
        role="group"
        aria-label="Photo storage scope"
      >
        {#each [
          { id: "active", label: "Active" },
          { id: "mission", label: "Missions" },
          { id: "scratch", label: "Scratch" },
          { id: "all", label: "All" },
        ] as opt (opt.id)}
          <button
            type="button"
            onclick={() => setScope(opt.id as PhotoQueryScope)}
            class="h-6 px-2 rounded-xs text-[11px] font-medium transition-colors cursor-pointer {mcStore.photosScope === opt.id
              ? 'bg-secondary text-foreground'
              : 'text-muted-foreground hover:text-foreground'}"
          >
            {opt.label}
          </button>
        {/each}
      </div>

      <!-- Source filter -->
      <div
        class="inline-flex items-center rounded-sm border border-border bg-background p-0.5"
        role="group"
        aria-label="Photo source filter"
      >
        {#each [
          { id: "all", label: "All" },
          { id: "scripted", label: "Scripted" },
          { id: "manual", label: "Manual" },
        ] as opt (opt.id)}
          <button
            type="button"
            onclick={() => (sourceFilter = opt.id as SourceFilter)}
            class="h-6 px-2 rounded-xs text-[11px] font-medium transition-colors cursor-pointer {sourceFilter === opt.id
              ? 'bg-secondary text-foreground'
              : 'text-muted-foreground hover:text-foreground'}"
          >
            {opt.label}
          </button>
        {/each}
      </div>
    </div>

    <!-- Inline Manual Shutter Form -->
    <form
      class="flex items-center gap-1.5"
      onsubmit={(e) => {
        e.preventDefault();
        void handleCapture();
      }}
    >
      <input
        type="text"
        bind:value={labelInput}
        placeholder="label (optional)..."
        aria-label="Photo label"
        class="h-7 w-36 rounded-sm border border-input bg-background px-2 tabular-mono text-[11.5px] text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-ring"
      />
      <select
        bind:value={scaleValue}
        aria-label="Supersampling scale"
        class="h-7 rounded-sm border border-input bg-background px-1.5 tabular-mono text-[11px] text-foreground focus:outline-none focus:ring-1 focus:ring-ring cursor-pointer"
      >
        <option value={1}>1× Res</option>
        <option value={2}>2× Res</option>
        <option value={4}>4× Res</option>
      </select>
      <button
        type="submit"
        disabled={!canCapture || mcStore.photoCapturing}
        title={canCapture
          ? "Capture HUD-free screenshot (POST /api/photo — staged PNG, WebP deferred)"
          : "Live photo capture requires KSP in Flight scene"}
        class="inline-flex items-center gap-1.5 h-7 px-2.5 rounded-sm text-[11.5px] font-semibold transition-colors cursor-pointer whitespace-nowrap {canCapture
          ? 'bg-primary text-primary-foreground hover:opacity-90'
          : 'border border-border bg-secondary text-muted-foreground opacity-60 cursor-not-allowed'}"
      >
        {#if mcStore.photoCapturing}
          <Loader2 class="h-3.5 w-3.5 animate-spin" />
          <span>Capturing…</span>
        {:else}
          <Camera class="h-3.5 w-3.5" />
          <span>Capture Photo</span>
        {/if}
      </button>
    </form>
  </div>

  <!-- Thumbnail Grid -->
  <div class="flex-1 min-h-0 overflow-y-auto p-3">
    {#if filteredPhotos.length === 0}
      <div class="h-full min-h-[140px] flex flex-col items-center justify-center gap-2 text-center text-muted-foreground">
        <Image class="h-6 w-6 opacity-40" />
        <div class="text-[12.5px]">
          {mcStore.photosLoading
            ? "Scanning photo_ops directories..."
            : "No mission photos captured yet for this filter."}
        </div>
        <div class="text-[11px] text-zinc-500 max-w-md">
          Manual shots stage directly as PNGs in <span class="tabular-mono">oops_tmp/</span> (zero mid-flight encoding)
          and archive to lossless WebP automatically on mission exit or when leaving Flight.
        </div>
      </div>
    {:else}
      <div class="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-2.5">
        {#each filteredPhotos as item (item.id)}
          <button
            type="button"
            onclick={() => mcStore.openPhotoLightbox(item.id)}
            class="group text-left rounded-sm border border-border bg-card overflow-hidden flex flex-col hover:border-zinc-500 transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
          >
            <div class="relative aspect-[16/9] w-full bg-[#060608] overflow-hidden border-b border-[color:var(--border-subtle)]">
              <img
                src={item.url}
                alt={item.label || item.filename}
                loading="lazy"
                class="h-full w-full object-cover transition-transform duration-200 group-hover:scale-[1.03]"
              />
              <div class="absolute top-1.5 left-1.5 right-1.5 flex items-center justify-between gap-1 pointer-events-none">
                <span
                  class="rounded-xs px-1.5 py-0.5 text-[9.5px] font-semibold uppercase tracking-wider tabular-mono backdrop-blur-xs border {item.source === 'manual'
                    ? 'border-sky-400/40 bg-zinc-950/80 text-sky-300'
                    : 'border-zinc-600/60 bg-zinc-950/80 text-zinc-200'}"
                >
                  {item.source}
                </span>
                <span
                  class="rounded-xs px-1.5 py-0.5 text-[9.5px] font-semibold uppercase tracking-wider tabular-mono backdrop-blur-xs border {item.status === 'archived_webp'
                    ? 'border-[color:var(--status-go-border)] bg-zinc-950/85 text-emerald-300'
                    : item.status === 'staged_png'
                      ? 'border-[color:var(--status-warn-border)] bg-zinc-950/85 text-amber-200'
                      : 'border-zinc-600 bg-zinc-950/85 text-zinc-300'}"
                >
                  {item.status === "archived_webp"
                    ? "WEBP"
                    : item.status === "staged_png"
                      ? "STAGED PNG"
                      : item.status === "converting"
                        ? "CONV"
                        : "PNG"}
                </span>
              </div>
            </div>

            <div class="px-2.5 py-2 flex flex-col gap-0.5 min-w-0">
              <div class="tabular-mono text-[11.5px] font-medium text-foreground truncate" title={item.filename}>
                {item.filename}
              </div>
              <div class="flex items-center justify-between gap-2 text-[10.5px] text-muted-foreground tabular-mono">
                <span class="truncate">
                  {item.body ? `${item.body} ${formatAltShort(item.alt_m)}` : item.mission ? item.mission : "scratch"}
                </span>
                <span class="shrink-0 text-zinc-500">
                  {formatSizeShort(item.size_bytes)} · {formatTimeAgo(item.mtime)}
                </span>
              </div>
            </div>
          </button>
        {/each}
      </div>
    {/if}
  </div>
</div>
