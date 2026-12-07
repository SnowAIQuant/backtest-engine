"use client";

import { TriangleAlert } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";

import { EquityCharts } from "@/components/backtests/equity-charts";
import { MonthlyHeatmap } from "@/components/backtests/monthly-heatmap";
import { PriceChart } from "@/components/backtests/price-chart";
import { MetricList, StatCards } from "@/components/backtests/stat-cards";
import { TradesTable } from "@/components/backtests/trades-table";
import { ErrorNote, PageHeader } from "@/components/page-header";
import { StatusBadge } from "@/components/status-badge";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";
import type { Run } from "@/lib/api/client";
import { date, dateTime, duration } from "@/lib/format";
import { isActive, useBacktest, useResults } from "@/lib/queries";

function Section({
  title,
  description,
  children,
}: {
  title: string;
  description?: string;
  children: React.ReactNode;
}) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        {description && <CardDescription>{description}</CardDescription>}
      </CardHeader>
      <CardContent>{children}</CardContent>
    </Card>
  );
}

function RunHeader({ run }: { run: Run }) {
  return (
    <PageHeader
      title={
        <span className="flex flex-wrap items-center gap-2">
          {run.strategy_name}
          <StatusBadge run={run} />
        </span>
      }
      description={
        <>
          <Link href={`/strategies/${run.strategy_id}`} className="underline">
            v{run.version}
          </Link>{" "}
          · {run.instruments.join(", ")} · {run.timeframe} · {date(run.start_date)} –{" "}
          {date(run.end_date)} · run {dateTime(run.created_at)}
          {run.duration_seconds !== null && ` in ${duration(run.duration_seconds)}`}
        </>
      }
    />
  );
}

function Results({ run }: { run: Run }) {
  const results = useResults(run.id, true);
  if (results.error) return <ErrorNote error={results.error} />;
  if (!results.data) return <Skeleton className="h-[600px]" />;
  const { metrics: m, equity, trades } = results.data;
  return (
    <div className="flex flex-col gap-6">
      {m.warnings.length > 0 && (
        <Alert>
          <TriangleAlert aria-hidden />
          <AlertTitle>Notes from the engine</AlertTitle>
          <AlertDescription>
            <ul className="list-disc pl-4">
              {m.warnings.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          </AlertDescription>
        </Alert>
      )}
      <StatCards m={m} />
      <Section
        title="Equity"
        description={`Daily equity${m.benchmark ? ` vs ${m.benchmark.name} buy-and-hold from the same capital` : ""}. Fills: ${m.fill_mode_label}.`}
      >
        <EquityCharts daily={equity.daily} benchmarkName={m.benchmark?.name ?? null} />
      </Section>
      <Section title="Price and trades" description="Adjusted prices; entries and exits marked.">
        <PriceChart
          runId={run.id}
          instruments={run.instruments}
          trades={trades}
          intraday={run.timeframe !== "1d"}
        />
      </Section>
      <Section
        title="Monthly returns"
        description="Each month from the previous month-end; Year compounds them."
      >
        <MonthlyHeatmap monthly={m.monthly_returns} />
      </Section>
      <Section title="All metrics" description="Ratios use daily returns, 252 days a year.">
        <MetricList m={m} />
      </Section>
      <Section title="Trades" description="Times in IST. P&L after charges.">
        <TradesTable trades={trades} filename={`backtest-${run.id}-trades.csv`} />
      </Section>
    </div>
  );
}

export function BacktestView() {
  const params = useParams<{ id: string }>();
  const id = Number(params.id);
  const run = useBacktest(id);
  if (run.error) return <ErrorNote error={run.error} />;
  if (!run.data) return <Skeleton className="h-96" />;
  const r = run.data;
  return (
    <>
      <RunHeader run={r} />
      {isActive(r) && (
        <Card>
          <CardContent className="flex flex-col gap-3 py-6">
            <div className="flex justify-between text-sm">
              <span className="capitalize">{r.stage}…</span>
              <span className="tabular text-muted-foreground">{Math.round(r.progress * 100)}%</span>
            </div>
            <Progress value={r.progress * 100} aria-label="Backtest progress" />
            <p className="text-muted-foreground text-xs">
              This page updates by itself. You can leave it; the run continues in the background.
            </p>
          </CardContent>
        </Card>
      )}
      {r.status === "failed" && (
        <Alert variant="destructive">
          <TriangleAlert aria-hidden />
          <AlertTitle>The backtest failed</AlertTitle>
          <AlertDescription>{r.error}</AlertDescription>
        </Alert>
      )}
      {r.status === "succeeded" && <Results run={r} />}
    </>
  );
}
