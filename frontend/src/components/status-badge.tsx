import { CheckCircle2, CircleDashed, Loader2, XCircle } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import type { Run } from "@/lib/api/client";
import { cn } from "@/lib/utils";

/** Status always pairs an icon with a label; color is never the only cue. */
const STYLE: Record<
  Run["status"],
  { label: string; icon: typeof CheckCircle2; className: string }
> = {
  queued: { label: "Queued", icon: CircleDashed, className: "bg-muted text-muted-foreground" },
  running: {
    label: "Running",
    icon: Loader2,
    className: "bg-blue-500/10 text-blue-700 dark:text-blue-300",
  },
  succeeded: {
    label: "Done",
    icon: CheckCircle2,
    className: "bg-green-600/10 text-green-800 dark:text-green-300",
  },
  failed: { label: "Failed", icon: XCircle, className: "bg-destructive/10 text-destructive" },
};

export function StatusBadge({ run }: { run: Pick<Run, "status" | "progress"> }) {
  const s = STYLE[run.status];
  const Icon = s.icon;
  return (
    <Badge className={cn("gap-1", s.className)}>
      <Icon className={cn(run.status === "running" && "animate-spin")} aria-hidden />
      {s.label}
      {run.status === "running" && (
        <span className="tabular">{Math.round(run.progress * 100)}%</span>
      )}
    </Badge>
  );
}
