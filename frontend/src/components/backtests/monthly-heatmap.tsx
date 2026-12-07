import type { Results } from "@/lib/api/client";
import { pct } from "@/lib/format";
import { cn } from "@/lib/utils";

type Monthly = Results["metrics"]["monthly_returns"];

/** Diverging blue (gain) / red (loss) around a neutral gray, 4 steps per arm. */
const BINS = [0.005, 0.02, 0.05, 0.1];

function cellStyle(v: number | null): { background: string; strong: boolean } {
  if (v === null || !Number.isFinite(v)) return { background: "transparent", strong: false };
  const step = BINS.filter((b) => Math.abs(v) >= b).length; // 0..4
  if (step === 0) return { background: "var(--viz-mid)", strong: false };
  return { background: `var(--viz-${v > 0 ? "pos" : "neg"}-${step})`, strong: step >= 3 };
}

function Cell({ value, label }: { value: number | null; label: string }) {
  const { background, strong } = cellStyle(value);
  return (
    <td className="p-0.5">
      <div
        title={value === null ? `${label}: no data` : `${label}: ${pct(value, 2, true)}`}
        className={cn(
          "tabular flex h-8 min-w-12 items-center justify-center rounded-md text-xs",
          value === null && "text-muted-foreground",
          strong && "text-white",
        )}
        style={{ background }}
      >
        {value === null ? "" : pct(value, 1, true)}
      </div>
    </td>
  );
}

export function MonthlyHeatmap({ monthly }: { monthly: Monthly }) {
  if (monthly.years.length === 0)
    return <p className="text-muted-foreground text-sm">No returns.</p>;
  return (
    <div className="flex flex-col gap-3">
      <div className="overflow-x-auto">
        <table className="w-full border-separate border-spacing-0 text-xs">
          <caption className="sr-only">Monthly returns by year</caption>
          <thead>
            <tr>
              <th className="text-muted-foreground p-1 text-left font-medium">Year</th>
              {monthly.months.map((m) => (
                <th key={m} className="text-muted-foreground p-1 font-medium">
                  {m}
                </th>
              ))}
              <th className="text-muted-foreground p-1 font-medium">Year</th>
            </tr>
          </thead>
          <tbody>
            {monthly.years.map((year, row) => (
              <tr key={year}>
                <th className="tabular p-1 pr-2 text-left font-medium">{year}</th>
                {monthly.months.map((m, col) => (
                  <Cell key={m} value={monthly.values[row][col] ?? null} label={`${m} ${year}`} />
                ))}
                <Cell value={monthly.year_totals[row] ?? null} label={`${year}`} />
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div
        className="text-muted-foreground flex flex-wrap items-center gap-1 text-xs"
        aria-label="Color scale"
      >
        <span className="mr-1">Loss</span>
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
        <span className="ml-1">Gain</span>
        <span className="ml-3">steps at ±0.5%, 2%, 5%, 10%</span>
      </div>
    </div>
  );
}
