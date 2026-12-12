"use client";

import { AlertTriangle, Eye, EyeOff, Info } from "lucide-react";
import { useMemo, useState } from "react";

import { CurveChart } from "@/components/optimise/curve-chart";
import { OBJECTIVES } from "@/components/optimise/optimise-form";
import { type Axis, ParamHeatmap } from "@/components/optimise/param-heatmap";
import { ErrorNote, PageHeader } from "@/components/page-header";
import { LinkButton } from "@/components/link-button";
import { StatusBadge } from "@/components/status-badge";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { Optimisation, Trial } from "@/lib/api/client";
import { date, num, pct } from "@/lib/format";
import { rangeValues } from "@/lib/optimise/params";
import { useOptimisation, useRevealHoldout, useTrials } from "@/lib/queries";

type Metrics = Record<string, number | null>;
type Flag = { code: string; severity: "warning" | "info"; message: string };
type Range = { label?: string | null; start: number; stop: number; step: number };
type WindowResult = {
  index: number;
  in_sample: { start: string; end: string };
  out_of_sample: { start: string; end: string };
  values: number[] | null;
  in_sample_metrics: Metrics | null;
  out_of_sample_metrics: Metrics | null;
  isolated_peak: boolean;
};

const RATIO = new Set(["sharpe", "calmar"]);
export const formatObjective = (objective: string) => (v: number | null | undefined) =>
  RATIO.has(objective) ? num(v) : pct(v, 1, true);

function MetricRow({ m, minTrades }: { m: Metrics | null | undefined; minTrades: number }) {
  if (!m) return <span className="text-muted-foreground">—</span>;
  const few = (m.trades ?? 0) < minTrades;
  return (
    <dl className="grid grid-cols-3 gap-x-4 gap-y-1 text-sm sm:grid-cols-6">
      {(
        [
          ["Total return", pct(m.total_return, 1, true)],
          ["CAGR", pct(m.cagr, 1, true)],
          ["Sharpe", num(m.sharpe)],
          ["Max drawdown", pct(m.max_drawdown, 1)],
          ["Trades", `${m.trades ?? 0}${few ? " *" : ""}`],
          ["Win rate", pct(m.win_rate, 0)],
        ] as const
      ).map(([k, v]) => (
        <div key={k}>
          <dt className="text-muted-foreground text-xs">{k}</dt>
          <dd className="tabular">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

function Flags({ flags }: { flags: Flag[] }) {
  if (!flags.length)
    return (
      <Alert>
        <Info aria-hidden />
        <AlertTitle>No robustness warnings</AlertTitle>
        <AlertDescription>
          The best result sits among similar ones and has enough trades. That is necessary, not
          sufficient: confirm on the holdout.
        </AlertDescription>
      </Alert>
    );
  return (
    <div className="flex flex-col gap-2" data-testid="warnings">
      {flags.map((f) => (
        <Alert key={f.code} variant={f.severity === "warning" ? "destructive" : "default"}>
          {f.severity === "warning" ? <AlertTriangle aria-hidden /> : <Info aria-hidden />}
          <AlertTitle>
            {{
              low_trades: "Too few trades to trust",
              isolated_peak: "Best parameters sit on an isolated peak",
              edge: "Best value is at the edge of a range",
              failed_trials: "Some backtests failed",
              oos_decay: "Results fall apart out of sample",
              unstable: "The chosen parameters jump around",
              no_valid: "No usable results",
            }[f.code] ?? f.code}
          </AlertTitle>
          <AlertDescription>{f.message}</AlertDescription>
        </Alert>
      ))}
    </div>
  );
}

function valuesText(ranges: Range[], values: number[] | null | undefined) {
  if (!values) return "—";
  return ranges.map((r, i) => `${r.label ?? `#${i + 1}`} ${values[i]}`).join(", ");
}

function TrialsTable({
  trials,
  ranges,
  format,
  minTrades,
}: {
  trials: Trial[];
  ranges: Range[];
  format: (v: number | null | undefined) => string;
  minTrades: number;
}) {
  const [sort, setSort] = useState<{ key: string; desc: boolean }>({
    key: "objective",
    desc: true,
  });
  const cols = ["objective", "total_return", "sharpe", "max_drawdown", "trades"] as const;
  const rows = useMemo(() => {
    const val = (t: Trial) => {
      if (sort.key.startsWith("p")) return t.values[Number(sort.key.slice(1))];
      return ((t.metrics ?? {}) as Metrics)[sort.key] ?? -Infinity;
    };
    return [...trials].sort((a, b) => (sort.desc ? val(b) - val(a) : val(a) - val(b)));
  }, [trials, sort]);
  const head = (key: string, label: string) => (
    <th key={key} scope="col" className="p-2 text-right font-medium">
      <button
        type="button"
        className="hover:underline"
        aria-sort={sort.key === key ? (sort.desc ? "descending" : "ascending") : undefined}
        onClick={() => setSort((s) => ({ key, desc: s.key === key ? !s.desc : true }))}
      >
        {label}
        {sort.key === key ? (sort.desc ? " ↓" : " ↑") : ""}
      </button>
    </th>
  );
  return (
    <div className="max-h-[28rem] overflow-auto">
      <table className="w-full text-sm" data-testid="trials-table">
        <thead className="bg-card sticky top-0">
          <tr className="border-b">
            {ranges.map((r, i) => head(`p${i}`, r.label ?? `#${i + 1}`))}
            {head("objective", "Objective")}
            {head("total_return", "Return")}
            {head("sharpe", "Sharpe")}
            {head("max_drawdown", "Max DD")}
            {head("trades", "Trades")}
          </tr>
        </thead>
        <tbody>
          {rows.map((t) => {
            const m = (t.metrics ?? {}) as Metrics;
            return (
              <tr key={t.id} className="tabular border-b last:border-0">
                {t.values.map((v, i) => (
                  <td key={i} className="p-2 text-right">
                    {v}
                  </td>
                ))}
                {t.status === "failed" ? (
                  <td colSpan={cols.length} className="text-destructive p-2 text-right text-xs">
                    {t.error}
                  </td>
                ) : (
                  <>
                    <td className="p-2 text-right font-medium">{format(m.objective)}</td>
                    <td className="p-2 text-right">{pct(m.total_return, 1, true)}</td>
                    <td className="p-2 text-right">{num(m.sharpe)}</td>
                    <td className="p-2 text-right">{pct(m.max_drawdown, 1)}</td>
                    <td
                      className="p-2 text-right"
                      title={(m.trades ?? 0) < minTrades ? "too few trades to trust" : undefined}
                    >
                      {m.trades ?? 0}
                      {(m.trades ?? 0) < minTrades && <span className="text-destructive"> *</span>}
                    </td>
                  </>
                )}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function HoldoutCard({ opt }: { opt: Optimisation }) {
  const reveal = useRevealHoldout(opt.id);
  const h = opt.holdout;
  if (h.status === "none") return null;
  const result = h.result as {
    values?: number[];
    metrics?: Metrics;
    equity?: [string, number][];
    low_trades?: boolean;
    error?: string;
  } | null;
  const ranges = opt.request.ranges as Range[];
  return (
    <Card data-testid="holdout">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          {h.status === "revealed" ? <Eye aria-hidden /> : <EyeOff aria-hidden />} Holdout{" "}
          <span className="text-muted-foreground text-sm font-normal">
            {date(h.start)} – {date(h.end)}
          </span>
        </CardTitle>
        <CardDescription>
          Data no backtest in this optimisation has seen. Reveal it once, when you&apos;ve settled
          on parameters: after that it&apos;s no longer unseen, and tuning further to it is
          overfitting again.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {h.earlier_reveals > 0 && (
          <p className="text-destructive text-sm">
            This strategy&apos;s holdout was revealed {h.earlier_reveals} time
            {h.earlier_reveals === 1 ? "" : "s"} before. Earlier looks may have shaped these
            choices, so treat it as less independent.
          </p>
        )}
        {(h.status === "hidden" || h.status === "failed") && (
          <>
            {h.status === "failed" && <p className="text-destructive text-sm">{result?.error}</p>}
            <div>
              <Button
                variant="outline"
                disabled={reveal.isPending || opt.status !== "succeeded"}
                onClick={() => {
                  if (
                    confirm(
                      `Backtest ${valuesText(ranges, (opt.result as { best?: { values: number[] } })?.best?.values)} on the holdout? Do this once, at the end.`,
                    )
                  )
                    reveal.mutate();
                }}
              >
                <Eye aria-hidden /> Reveal holdout result
              </Button>
            </div>
            {reveal.error && <ErrorNote error={reveal.error} />}
          </>
        )}
        {h.status === "running" && <p className="text-sm">Testing on the holdout…</p>}
        {h.status === "revealed" && result?.metrics && (
          <>
            <p className="text-sm">
              With {valuesText(ranges, result.values)}, revealed {date(h.revealed_at)}:
            </p>
            <MetricRow m={result.metrics} minTrades={opt.min_trades} />
            {result.low_trades && (
              <p className="text-destructive text-sm">
                Too few trades on the holdout to tell skill from luck.
              </p>
            )}
            {result.equity && <CurveChart points={result.equity} label="Holdout" />}
          </>
        )}
      </CardContent>
    </Card>
  );
}

export function OptimisationView({ id }: { id: number }) {
  const { data: opt, error } = useOptimisation(id);
  const done = opt?.status === "succeeded";
  const { data: trials } = useTrials(id, done);
  if (error) return <ErrorNote error={error} />;
  if (!opt) return <p className="text-muted-foreground text-sm">Loading…</p>;

  const ranges = opt.request.ranges as Range[];
  const objective = opt.request.objective as string;
  const objectiveLabel = OBJECTIVES.find(([k]) => k === objective)?.[1] ?? objective;
  const format = formatObjective(objective);
  const result = (opt.result ?? {}) as {
    best?: { values: number[]; metrics: Metrics } | null;
    warnings?: Flag[];
    windows?: WindowResult[];
    out_of_sample?: Metrics;
    out_of_sample_equity?: [string, number][];
    efficiency?: number | null;
  };
  const axes: Axis[] = ranges.map((r, i) => ({
    label: r.label ?? `#${i + 1}`,
    values: rangeValues(r.start, r.stop, r.step),
  }));
  const walk = opt.kind === "walk_forward";
  // the heatmap/table show the grid (or, in walk-forward, the last window's in-sample grid)
  const lastWindow = walk ? (result.windows?.length ?? 1) - 1 : -1;
  const shown = (trials ?? []).filter((t) => t.window === lastWindow);
  const periods = opt.periods as { optimise: { start: string; end: string } };

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title={
          <span className="flex flex-wrap items-center gap-2">
            {walk ? "Walk-forward" : "Grid search"}: {opt.strategy_name}{" "}
            <span className="text-muted-foreground text-base font-normal">v{opt.version}</span>
            <StatusBadge run={opt} />
          </span>
        }
        description={`${objectiveLabel} · ${date(periods.optimise.start)} – ${date(periods.optimise.end)} · ${opt.trials_total} backtests`}
        actions={
          <LinkButton variant="outline" href={`/strategies/${opt.strategy_id}/optimise`}>
            New optimisation
          </LinkButton>
        }
      />
      {opt.status === "failed" && <ErrorNote error={new Error(opt.error ?? "failed")} />}
      {(opt.status === "queued" || opt.status === "running") && (
        <Card>
          <CardContent className="flex flex-col gap-2 text-sm">
            <p>
              {opt.stage === "finalizing"
                ? "Testing out of sample and combining…"
                : `${opt.trials_done} of ${opt.trials_total} backtests done`}
            </p>
            <div className="bg-muted h-2 rounded-full">
              <div
                className="h-2 rounded-full bg-[var(--viz-series-1)] transition-all"
                style={{ width: `${Math.round(opt.progress * 100)}%` }}
              />
            </div>
          </CardContent>
        </Card>
      )}
      {opt.skipped.length > 0 && (
        <p className="text-muted-foreground text-xs">
          Skipped combinations the spec rejects: {opt.skipped.join("; ")}
        </p>
      )}
      {done && (
        <>
          <Flags flags={result.warnings ?? []} />
          <Card>
            <CardHeader>
              <CardTitle>{walk ? "Parameters for going forward" : "Best parameters"}</CardTitle>
              <CardDescription>
                {walk
                  ? "Chosen on the most recent in-sample window. The out-of-sample results below are the honest estimate of how this process performs."
                  : `Highest ${objectiveLabel} in sample. Expect worse on new data.`}
              </CardDescription>
            </CardHeader>
            <CardContent className="flex flex-col gap-3">
              <p className="font-medium" data-testid="best-values">
                {valuesText(ranges, result.best?.values)}
              </p>
              <MetricRow m={result.best?.metrics} minTrades={opt.min_trades} />
            </CardContent>
          </Card>

          {walk && result.windows && (
            <Card>
              <CardHeader>
                <CardTitle>Out of sample</CardTitle>
                <CardDescription>
                  Each window&apos;s winner, tested on the following unseen stretch, chained into
                  one curve.
                  {result.efficiency !== null &&
                    result.efficiency !== undefined &&
                    ` Walk-forward efficiency (out-of-sample ÷ in-sample ${objectiveLabel}): ${num(result.efficiency)}.`}
                </CardDescription>
              </CardHeader>
              <CardContent className="flex flex-col gap-4">
                <MetricRow m={result.out_of_sample} minTrades={opt.min_trades} />
                {result.out_of_sample_equity && result.out_of_sample_equity.length > 1 && (
                  <CurveChart points={result.out_of_sample_equity} label="Out of sample" />
                )}
                <div className="overflow-x-auto">
                  <table className="w-full text-sm" data-testid="windows-table">
                    <thead>
                      <tr className="border-b text-left">
                        <th className="p-2 font-medium">#</th>
                        <th className="p-2 font-medium">In sample</th>
                        <th className="p-2 font-medium">Out of sample</th>
                        <th className="p-2 font-medium">Chosen</th>
                        <th className="p-2 text-right font-medium">IS {objectiveLabel}</th>
                        <th className="p-2 text-right font-medium">OOS {objectiveLabel}</th>
                        <th className="p-2 text-right font-medium">OOS trades</th>
                      </tr>
                    </thead>
                    <tbody>
                      {result.windows.map((w) => (
                        <tr key={w.index} className="tabular border-b last:border-0">
                          <td className="p-2">{w.index + 1}</td>
                          <td className="p-2">
                            {date(w.in_sample.start)} – {date(w.in_sample.end)}
                          </td>
                          <td className="p-2">
                            {date(w.out_of_sample.start)} – {date(w.out_of_sample.end)}
                          </td>
                          <td className="p-2">
                            {valuesText(ranges, w.values)}
                            {w.isolated_peak && (
                              <span className="text-destructive" title="isolated peak">
                                {" "}
                                ▲
                              </span>
                            )}
                          </td>
                          <td className="p-2 text-right">
                            {format(w.in_sample_metrics?.objective)}
                          </td>
                          <td className="p-2 text-right">
                            {format(w.out_of_sample_metrics?.[objective])}
                          </td>
                          <td className="p-2 text-right">
                            {w.out_of_sample_metrics?.trades ?? "—"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </CardContent>
            </Card>
          )}

          {axes.length >= 2 && shown.length > 0 && (
            <Card>
              <CardHeader>
                <CardTitle>Heatmap</CardTitle>
                {walk && <CardDescription>The most recent in-sample window.</CardDescription>}
              </CardHeader>
              <CardContent>
                <ParamHeatmap
                  axes={axes}
                  trials={shown}
                  format={format}
                  objectiveLabel={objectiveLabel}
                  best={result.best?.values ?? null}
                  minTrades={opt.min_trades}
                />
              </CardContent>
            </Card>
          )}
          {shown.length > 0 && (
            <Card>
              <CardHeader>
                <CardTitle>All combinations</CardTitle>
                <CardDescription>
                  {walk ? "Most recent in-sample window. " : ""}* fewer than {opt.min_trades}{" "}
                  trades.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <TrialsTable
                  trials={shown}
                  ranges={ranges}
                  format={format}
                  minTrades={opt.min_trades}
                />
              </CardContent>
            </Card>
          )}
          <HoldoutCard opt={opt} />
        </>
      )}
    </div>
  );
}
