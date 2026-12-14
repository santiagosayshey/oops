<script lang="ts">
  import type { Snippet } from "svelte";
  import { tv, type VariantProps } from "tailwind-variants";
  import { cn } from "$lib/utils";

  const badgeVariants = tv({
    base: "inline-flex items-center gap-1.5 rounded-sm border px-2 py-0.5 text-[11.5px] font-medium whitespace-nowrap transition-colors",
    variants: {
      variant: {
        default: "border-border bg-secondary text-foreground",
        muted: "border-border bg-transparent text-muted-foreground",
        go: "border-[color:var(--status-go-border)] bg-[color:var(--status-go-bg)] text-green-300",
        warn: "border-[color:var(--status-warn-border)] bg-[color:var(--status-warn-bg)] text-amber-200",
        danger:
          "border-[color:var(--status-danger-border)] bg-[color:var(--status-danger-bg)] text-red-300",
      },
    },
    defaultVariants: {
      variant: "default",
    },
  });

  type Props = VariantProps<typeof badgeVariants> & {
    class?: string;
    children?: Snippet;
  };

  let { variant = "default", class: className = "", children }: Props = $props();
</script>

<span class={cn(badgeVariants({ variant }), className)}>
  {@render children?.()}
</span>
