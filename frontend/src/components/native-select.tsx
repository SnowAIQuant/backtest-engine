import { cn } from "@/lib/utils";

/** A native <select> styled like the other inputs (accessible and mobile-friendly). */
export function NativeSelect({ className, ...props }: React.ComponentProps<"select">) {
  return (
    <select
      className={cn(
        "border-input focus-visible:border-ring focus-visible:ring-ring/50 dark:bg-input/30 h-8 rounded-lg border bg-transparent px-2.5 text-sm outline-none focus-visible:ring-3",
        className,
      )}
      {...props}
    />
  );
}
