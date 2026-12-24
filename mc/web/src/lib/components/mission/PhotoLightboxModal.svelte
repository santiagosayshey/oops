<script lang="ts">
  import { mcStore } from "$lib/stores/mc.svelte";
  import type { PhotoItem } from "$lib/types/mc";
  import { Archive, ChevronLeft, ChevronRight, Copy, Loader2, X } from "lucide-svelte";

  const photos = $derived(mcStore.photos);
  const activeId = $derived(mcStore.lightboxPhotoId);
  const activeIndex = $derived(activeId ? photos.findIndex((p) => p.id === activeId) : -1);
  const photo = $derived<PhotoItem | null>(activeIndex >= 0 ? photos[activeIndex] : null);

  function close() {
    mcStore.openPhotoLightbox(null);
  }

  function showPrev() {
    if (photos.length <= 1 || activeIndex < 0) return;
    const prevIdx = (activeIndex - 1 + photos.length) % photos.length;
    mcStore.openPhotoLightbox(photos[prevIdx].id);
  }

  function showNext() {
    if (photos.length <= 1 || activeIndex < 0) return;
    const nextIdx = (activeIndex + 1) % photos.length;
    mcStore.openPhotoLightbox(photos[nextIdx].id);
  }

  async function copyPath(p: string) {
    try {
      await navigator.clipboard.writeText(p);
      mcStore.pushToast(`Copied ${p}`, "default", 2400);
    } catch {
      mcStore.pushToast(p, "default", 3200);
    }
  }

  function formatAlt(m: number | null): string {
    if (m === null || !Number.isFinite(m)) return "—";
    if (Math.abs(m) >= 1_000_000) return `${(m / 1_000_000).toFixed(2)} Mm`;
    if (Math.abs(m) >= 1000) return `${(m / 1000).toFixed(1)} km`;
    return `${Math.round(m)} m`;
  }

  function formatMet(sec: number | null): string {
    if (sec === null || !Number.isFinite(sec)) return "—";
    const total = Math.max(0, Math.floor(sec));
    const d = Math.floor(total / 86400);
    const h = Math.floor((total % 86400) / 3600);
    const m = Math.floor((total % 3600) / 60);
    const s = total % 60;
    const hms = `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
    return d > 0 ? `T+${d}d ${hms}` : `T+${hms}`;
  }

  function formatBytes(n: number): string {
    if (!Number.isFinite(n) || n <= 0) return "—";
    if (n >= 1_048_576) return `${(n / 1_048_576).toFixed(2)} MB`;
    if (n >= 1024) return `${(n / 1024).toFixed(1)} KB`;
    return `${n} B`;
  }

  function formatTimestamp(epochSec: number): string {
    if (!epochSec) return "—";
    return new Date(epochSec * 1000).toLocaleString();
  }

  function handleKeydown(e: KeyboardEvent) {
    if (!photo) return;
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      close();
    } else if (e.key === "ArrowLeft") {
      e.preventDefault();
      showPrev();
    } else if (e.key === "ArrowRight") {
      e.preventDefault();
      showNext();
    }
  }
</script>

<svelte:window onkeydown={handleKeydown} />

{#if photo}
  <div
    class="fixed inset-0 z-50 flex items-center justify-center bg-black/85 backdrop-blur-xs p-5"
    role="dialog"
    aria-modal="true"
    aria-label="Photo op preview"
    tabindex="-1"
  >
    <button
      type="button"
      aria-label="Close photo preview backdrop"
      onclick={close}
      class="fixed inset-0 z-0 cursor-default bg-transparent border-0 p-0"
    ></button>
    <div
      class="relative z-10 w-full max-w-[1040px] max-h-[92vh] rounded-md border border-zinc-700 bg-popover text-popover-foreground shadow-2xl overflow-hidden flex flex-col"
    >
      <!-- Header -->
      <div class="px-4 py-3 border-b border-border flex items-center justify-between gap-3 shrink-0">
        <div class="flex items-center gap-2 min-w-0">
          <span
            class="inline-flex items-center rounded-xs px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider tabular-mono border {photo.source === 'manual'
              ? 'border-sky-500/40 bg-sky-500/15 text-sky-300'
              : 'border-zinc-700 bg-secondary text-zinc-300'}"
          >
            {photo.source}
          </span>
          <span
            class="inline-flex items-center rounded-xs px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider tabular-mono border {photo.status === 'archived_webp'
              ? 'border-[color:var(--status-go-border)] bg-[color:var(--status-go-bg)] text-emerald-300'
              : photo.status === 'staged_png'
                ? 'border-[color:var(--status-warn-border)] bg-[color:var(--status-warn-bg)] text-amber-200'
                : 'border-border bg-secondary text-muted-foreground'}"
          >
            {photo.status === "archived_webp"
              ? "WEBP ARCHIVED"
              : photo.status === "staged_png"
                ? "STAGED PNG"
                : photo.status === "converting"
                  ? "CONVERTING"
                  : "PNG ARCHIVED"}
          </span>
          <span class="tabular-mono text-[13px] font-semibold text-foreground truncate" title={photo.filename}>
            {photo.filename}
          </span>
        </div>

        <div class="flex items-center gap-1.5 shrink-0">
          {#if photos.length > 1}
            <span class="tabular-mono text-[11px] text-muted-foreground mr-1">
              {activeIndex + 1} / {photos.length}
            </span>
            <button
              type="button"
              onclick={showPrev}
              class="inline-flex items-center gap-1 h-7 px-2 rounded-xs border border-border bg-card text-[11.5px] text-muted-foreground hover:text-foreground hover:bg-secondary cursor-pointer"
              title="Previous photo (Left arrow)"
            >
              <ChevronLeft class="h-3.5 w-3.5" />
              <span>Prev</span>
            </button>
            <button
              type="button"
              onclick={showNext}
              class="inline-flex items-center gap-1 h-7 px-2 rounded-xs border border-border bg-card text-[11.5px] text-muted-foreground hover:text-foreground hover:bg-secondary cursor-pointer"
              title="Next photo (Right arrow)"
            >
              <span>Next</span>
              <ChevronRight class="h-3.5 w-3.5" />
            </button>
          {/if}
          <button
            type="button"
            onclick={close}
            class="inline-flex items-center justify-center h-7 w-7 rounded-xs border border-border bg-card text-muted-foreground hover:text-foreground hover:bg-secondary cursor-pointer"
            aria-label="Close preview"
          >
            <X class="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      <!-- Body: Image Stage + Metadata Sidebar -->
      <div class="flex-1 min-h-0 grid grid-cols-1 md:grid-cols-[minmax(0,1fr)_280px] overflow-auto">
        <div class="bg-[#050507] flex items-center justify-center p-4 border-b md:border-b-0 md:border-r border-border min-h-[300px]">
          <img
            src={photo.url}
            alt={photo.label || photo.filename}
            class="max-w-full max-h-[68vh] object-contain rounded-xs border border-zinc-800/80 shadow-lg"
          />
        </div>

        <div class="p-4 flex flex-col gap-4 text-[12px] overflow-y-auto">
          <div>
            <div class="text-[10px] font-semibold uppercase tracking-[0.08em] text-muted-foreground mb-2">
              Capture Metadata
            </div>
            <div class="flex flex-col gap-1.5">
              <div class="flex justify-between gap-2">
                <span class="text-muted-foreground">Label</span>
                <span class="tabular-mono text-foreground text-right truncate">{photo.label}</span>
              </div>
              <div class="flex justify-between gap-2">
                <span class="text-muted-foreground">Scope</span>
                <span class="tabular-mono text-foreground">{photo.mission ? `missions/${photo.mission}` : "scratch/photos"}</span>
              </div>
              <div class="flex justify-between gap-2">
                <span class="text-muted-foreground">Mission Time</span>
                <span class="tabular-mono text-foreground">{formatMet(photo.met_s)}</span>
              </div>
              <div class="flex justify-between gap-2">
                <span class="text-muted-foreground">Body / Alt</span>
                <span class="tabular-mono text-foreground">
                  {photo.body ?? "—"} · {formatAlt(photo.alt_m)}
                </span>
              </div>
              <div class="flex justify-between gap-2">
                <span class="text-muted-foreground">Phase</span>
                <span class="tabular-mono text-foreground truncate">{photo.phase ?? "—"}</span>
              </div>
              <div class="flex justify-between gap-2">
                <span class="text-muted-foreground">Scale / HUD</span>
                <span class="tabular-mono text-foreground">
                  {photo.scale}× · {photo.hide_ui ? "HUD Hidden" : "HUD Shown"}
                </span>
              </div>
              <div class="flex justify-between gap-2">
                <span class="text-muted-foreground">File Size</span>
                <span class="tabular-mono text-foreground">{formatBytes(photo.size_bytes)}</span>
              </div>
              <div class="flex justify-between gap-2">
                <span class="text-muted-foreground">Captured</span>
                <span class="tabular-mono text-foreground text-right text-[11px]">{formatTimestamp(photo.mtime)}</span>
              </div>
            </div>
          </div>

          <div>
            <div class="text-[10px] font-semibold uppercase tracking-[0.08em] text-muted-foreground mb-2">
              Archive Pipeline
            </div>
            <div class="flex flex-col gap-1.5 text-[11px]">
              <div class="flex items-center gap-2 px-2.5 py-1.5 rounded-xs border border-[color:var(--border-subtle)] bg-background">
                <span class="h-1.5 w-1.5 rounded-full bg-[var(--status-go)] shrink-0"></span>
                <span>1. KSP HUD hidden &amp; PNG staged</span>
              </div>
              <div class="flex items-center gap-2 px-2.5 py-1.5 rounded-xs border border-[color:var(--border-subtle)] bg-background">
                <span
                  class="h-1.5 w-1.5 rounded-full shrink-0 {photo.status === 'archived_webp' || photo.status === 'archived_png'
                    ? 'bg-[var(--status-go)]'
                    : 'bg-[var(--status-warn)]'}"
                ></span>
                <span>
                  {photo.status === "archived_webp"
                    ? "2. Lossless WebP archived"
                    : photo.status === "staged_png"
                      ? "2. Deferred until exit / idle (zero flight CPU)"
                      : "2. Archiving lossless WebP…"}
                </span>
              </div>
            </div>

            {#if photo.status === "staged_png"}
              <button
                type="button"
                disabled={mcStore.photoArchiving}
                onclick={() => mcStore.archivePhotos(photo.scope === "scratch" ? "scratch" : "mission", photo.run_id)}
                class="mt-2.5 w-full inline-flex items-center justify-center gap-1.5 h-8 rounded-xs border border-[color:var(--status-warn-border)] bg-[color:var(--status-warn-bg)] text-amber-200 text-[11.5px] font-medium hover:bg-amber-500/20 disabled:opacity-50 cursor-pointer"
              >
                {#if mcStore.photoArchiving}
                  <Loader2 class="h-3.5 w-3.5 animate-spin" />
                  <span>Archiving WebP…</span>
                {:else}
                  <Archive class="h-3.5 w-3.5" />
                  <span>Archive to WebP Now</span>
                {/if}
              </button>
            {/if}
          </div>

          <div>
            <div class="text-[10px] font-semibold uppercase tracking-[0.08em] text-muted-foreground mb-1.5">
              {photo.status === "staged_png" ? "Staged Path" : "Archive Path"}
            </div>
            <div class="p-2 rounded-xs border border-[color:var(--border-subtle)] bg-background tabular-mono text-[10.5px] text-muted-foreground break-all">
              {photo.path}
            </div>
            {#if photo.archive_path && photo.archive_path !== photo.path}
              <div class="mt-2 text-[10px] font-semibold uppercase tracking-[0.08em] text-muted-foreground mb-1">
                Target Archive
              </div>
              <div class="p-2 rounded-xs border border-[color:var(--border-subtle)] bg-background tabular-mono text-[10.5px] text-zinc-500 break-all">
                {photo.archive_path}
              </div>
            {/if}
            <button
              type="button"
              onclick={() => copyPath(photo.archive_path || photo.path)}
              class="mt-2 w-full inline-flex items-center justify-center gap-1.5 h-7 rounded-xs border border-border bg-secondary text-[11.5px] text-foreground hover:bg-accent cursor-pointer"
            >
              <Copy class="h-3 w-3" />
              <span>Copy Path</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  </div>
{/if}
