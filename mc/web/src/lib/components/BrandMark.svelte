<script lang="ts">
  interface Props {
    compact?: boolean;
  }
  let { compact = false }: Props = $props();
</script>

<div class="inline-flex items-center gap-2 select-none">
  <span
    aria-hidden="true"
    class="inline-flex items-center justify-center leading-none -translate-y-[1.5px] {compact ? 'text-[18px]' : 'text-[20px]'}"
  >
    🌍
  </span>
  <span
    class="font-bold tracking-[0.12em] text-foreground leading-none {compact ? 'text-[15.5px]' : 'text-[17px]'}"
    style="font-family: 'Chakra Petch', var(--font-sans);"
  >
    OOPS
  </span>
</div>
