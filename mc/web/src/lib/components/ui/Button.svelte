<script lang="ts">
  import type { Snippet } from "svelte";
  import type { HTMLButtonAttributes } from "svelte/elements";
  import { tv, type VariantProps } from "tailwind-variants";
  import { cn } from "$lib/utils";

  const buttonVariants = tv({
    base: "inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-md text-[13.5px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring disabled:pointer-events-none disabled:opacity-45 cursor-pointer select-none",
    variants: {
      variant: {
        default: "bg-primary text-primary-foreground hover:bg-zinc-200",
        secondary: "bg-secondary text-secondary-foreground border border-border hover:bg-accent",
        outline: "border border-border bg-transparent text-foreground hover:bg-secondary",
        ghost: "bg-transparent text-muted-foreground hover:bg-secondary hover:text-foreground",
        destructive:
          "border border-[color:var(--status-danger-border)] bg-[color:var(--status-danger-bg)] text-red-300 hover:bg-destructive hover:text-destructive-foreground hover:border-destructive",
        warn: "bg-[color:var(--status-warn)] text-zinc-950 font-semibold hover:bg-amber-400",
      },
      size: {
        default: "h-9 px-3.5",
        sm: "h-8 px-2.5 text-[12.5px]",
        lg: "h-10 px-4.5 text-[14px]",
        icon: "h-8 w-8 p-0",
      },
    },
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  });

  type Props = HTMLButtonAttributes &
    VariantProps<typeof buttonVariants> & {
      class?: string;
      children?: Snippet;
    };

  let {
    variant = "default",
    size = "default",
    class: className = "",
    children,
    ...rest
  }: Props = $props();
</script>

<button class={cn(buttonVariants({ variant, size }), className)} {...rest}>
  {@render children?.()}
</button>
