"use client";

import { useState } from "react";

import { NativeSelect } from "@/components/native-select";
import type { Trial } from "@/lib/api/client";
import { cn } from "@/lib/utils";

export type Axis = { label: string; values: number[] };

/** Diverging around 0, scaled to the largest |value| on the grid (4 steps per arm). */
function cellStyle(v: number | null, maxAbs: number) {
  if (v === null || !maxAbs) return { background: "transparent", strong: false };
  const share = Math.abs(v) / maxAbs;
  if (share < 0.05) return { background: "var(--viz-mid)", strong: false };
  const step = Math.min(4, Math.ceil(share * 4));
  return { background: `var(--viz-${v > 0 ? "pos" : "neg"}-${step})`, strong: step >= 3 };
}

const same = (a: number, b: number) => Math.abs(a - b) < 1e-9;

/**
 * The objective over two parameters. With more than two, each cell shows the best result over
 * the others. The best combination is ringed; cells with too few trades are marked.
 */
export function ParamHeatmap({
  axes,
  trials,
  format,
  objectiveLabel,
  best,
  minTrades,
}: {
  axes: Axis[];
  trials: Trial[];
  format: (v: number | null) => string;
  objectiveLabel: string;
  best: number[] | null;
  minTrades: number;
}) {
  const [x, setX] = useState(0);
  const [y, setY] = useState(Math.min(1, axes.length - 1));
  if (axes.length < 2) return null;

  const cell = (xv: number, yv: number) => {
    let top: Trial | null = null;
    for (const t of trials) {
      const v = t.metrics?.objective as number | null | undefined;
      if (t.status !== "succeeded" || v === null || v === undefined) continue;
      if (!same(t.values[x], xv) || !same(t.values[y], yv)) continue;
      if (!top || v > (top.metrics!.objective as number)) top = t;
    }
    return top;
  };
  const rows = axes[y].values.map((yv) => axes[x].values.map((xv) => cell(xv, yv)));
  const maxAbs = Math.max(
    0,
    ...rows.flat().map((t) => Math.abs((t?.metrics?.objective as number) ?? 0)),
  );

  return (
    <div className="flex flex-col gap-3">
      {axes.length > 2 && (
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <label className="flex items-center gap-1">
            Across
            <NativeSelect value={x} onChange={(e) => setX(Number(e.target.value))}>
              {axes.map((a, i) => (
                <option key={i} value={i} disabled={i === y}>
                  {a.label}
                </option>
              ))}
            </NativeSelect>
          </label>
          <label className="flex items-center gap-1">
            Down
            <NativeSelect value={y} onChange={(e) => setY(Number(e.target.value))}>
              {axes.map((a, i) => (
                <option key={i} value={i} disabled={i === x}>
                  {a.label}
                </option>
              ))}
            </NativeSelect>
          </label>
          <span className="text-muted-foreground">Each cell: best over the other parameters.</span>
        </div>
      )}
      <div className="overflow-x-auto">
        <table className="border-separate border-spacing-0 text-xs" data-testid="heatmap">
          <caption className="text-muted-foreground mb-1 text-left">
            {objectiveLabel} by {axes[y].label} (down) and {axes[x].label} (across)
          </caption>
          <thead>
            <tr>
              <th className="p-1" />
              {axes[x].values.map((v) => (
                <th key={v} scope="col" className="tabular text-muted-foreground p-1 font-medium">
                  {v}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, r) => (
              <tr key={axes[y].values[r]}>
                <th scope="row" className="tabular text-muted-foreground p-1 pr-2 text-right">
                  {axes[y].values[r]}
                </th>
                {row.map((t, c) => {
                  const v = (t?.metrics?.objective as number | null | undefined) ?? null;
                  const trades = (t?.metrics?.trades as number | undefined) ?? 0;
                  const isBest = !!best && !!t && t.values.every((tv, i) => same(tv, best[i]));
                  const few = !!t && trades < minTrades;
                  const { background, strong } = cellStyle(v, maxAbs);
                  return (
                    <td key={c} className="p-0.5">
                      <div
                        title={
                          t
                            ? `${axes[y].label} ${axes[y].values[r]}, ${axes[x].label} ${axes[x].values[c]}: ${format(v)}, ${trades} trades${few ? " (too few to trust)" : ""}`
                            : "no result"
                        }
                        data-best={isBest || undefined}
                        className={cn(
                          "tabular flex h-8 min-w-14 items-center justify-center rounded-md",
                          strong && "text-white",
                          !t && "text-muted-foreground",
                          isBest && "ring-2 ring-[var(--viz-text-1)] ring-offset-1",
                          few && "underline decoration-dotted underline-offset-2",
                        )}
                        style={{ background }}
                      >
                        {t ? format(v) : "–"}
                        {few && <span aria-label="few trades">*</span>}
                      </div>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="text-muted-foreground flex flex-wrap items-center gap-1 text-xs">
        <span className="mr-1">Worse</span>
        {[4, 3, 2, 1].map((s) => (
          <span
            key={`n${s}`}
            className="h-3 w-6 rounded-sm"
            style={{ background: `var(--viz-neg-${s})` }}
          />
        ))}
        <span className="h-3 w-6 rounded-sm" style={{ background: "var(--viz-mid)" }} />
        {[1, 2, 3, 4].map((s) => (
          <span
            key={`p${s}`}
            className="h-3 w-6 rounded-sm"
            style={{ background: `var(--viz-pos-${s})` }}
          />
        ))}
        <span className="ml-1">Better</span>
        <span className="ml-3">
          Ringed: best. * fewer than {minTrades} trades. A good result surrounded by good results (a
          plateau) is more trustworthy than a lone bright cell.
        </span>
      </div>
    </div>
  );
}
