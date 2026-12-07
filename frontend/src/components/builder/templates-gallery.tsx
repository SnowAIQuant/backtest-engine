"use client";

import { FilePlus2 } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { blankSpec } from "@/lib/spec/model";
import type { JsonObject } from "@/lib/spec/path";
import { describeCondition } from "@/lib/spec/summary";
import { cloneSpec, TEMPLATES } from "@/lib/spec/templates";

function TemplateCard({ spec, onPick }: { spec: JsonObject; onPick: () => void }) {
  const meta = spec.metadata as { name?: string; description?: string } | undefined;
  const entry = spec.entry as { long?: unknown; short?: unknown } | undefined;
  return (
    <button
      type="button"
      onClick={onPick}
      className="bg-card hover:border-ring focus-visible:ring-ring/50 flex flex-col gap-2 rounded-xl border p-4 text-left outline-none focus-visible:ring-3"
    >
      <span className="font-medium">{meta?.name}</span>
      <span className="text-muted-foreground text-sm">{meta?.description}</span>
      {entry?.long !== undefined && (
        <span className="text-xs">
          <span className="text-muted-foreground">Buy when </span>
          {describeCondition(entry.long)}
        </span>
      )}
      <span className="mt-auto flex flex-wrap gap-1 pt-1">
        <Badge variant="outline">{String(spec.timeframe)}</Badge>
        <Badge variant="outline">
          {String((spec.universe as { segment?: string })?.segment).replace("equity_", "")}
        </Badge>
        {entry?.short !== undefined && <Badge variant="outline">long + short</Badge>}
      </span>
    </button>
  );
}

/** Start from one of the example specs (docs/examples) or a blank strategy. */
export function TemplatesGallery({ onPick }: { onPick: (spec: JsonObject) => void }) {
  return (
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
      <button
        type="button"
        onClick={() => onPick(blankSpec())}
        className="hover:border-ring focus-visible:ring-ring/50 text-muted-foreground flex min-h-36 flex-col items-center justify-center gap-2 rounded-xl border border-dashed p-4 outline-none focus-visible:ring-3"
      >
        <FilePlus2 aria-hidden />
        <span className="text-foreground font-medium">Blank strategy</span>
        <span className="text-xs">A simple SMA cross to edit</span>
      </button>
      {TEMPLATES.map((t) => (
        <TemplateCard key={t.id} spec={t.spec} onPick={() => onPick(cloneSpec(t.spec))} />
      ))}
    </div>
  );
}
