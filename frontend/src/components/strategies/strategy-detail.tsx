"use client";

import { useQueryClient } from "@tanstack/react-query";
import { Pencil, Play, Trash2 } from "lucide-react";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";

import { BacktestsTable } from "@/components/backtests/backtests-table";
import { NativeSelect } from "@/components/native-select";
import { ErrorNote, PageHeader } from "@/components/page-header";
import { SpecEditor } from "@/components/strategies/spec-editor";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { api, call } from "@/lib/api/client";
import { date, money } from "@/lib/format";
import { canonicalSpec } from "@/lib/spec-order";
import {
  keys,
  useDeleteStrategy,
  useStartBacktest,
  useStrategy,
  useVersion,
  useVersions,
} from "@/lib/queries";

type Spec = {
  timeframe?: string;
  universe?: { segment?: string; instruments?: { exchange: string; symbol: string }[] };
  backtest?: {
    start_date?: string;
    end_date?: string;
    initial_capital?: number;
    charges_profile?: string;
  };
};

function SpecFacts({ spec }: { spec: Spec }) {
  const facts: [string, string][] = [
    ["Timeframe", spec.timeframe ?? "—"],
    ["Segment", spec.universe?.segment?.replace("equity_", "") ?? "—"],
    ["Instruments", spec.universe?.instruments?.map((i) => i.symbol).join(", ") ?? "—"],
    ["Period", `${date(spec.backtest?.start_date)} – ${date(spec.backtest?.end_date)}`],
    ["Capital", money(spec.backtest?.initial_capital)],
    ["Charges", spec.backtest?.charges_profile ?? "—"],
  ];
  return (
    <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-sm sm:grid-cols-3">
      {facts.map(([k, v]) => (
        <div key={k} className="min-w-0">
          <dt className="text-muted-foreground text-xs">{k}</dt>
          <dd className="truncate font-medium" title={v}>
            {v}
          </dd>
        </div>
      ))}
    </dl>
  );
}

function RunForm({ strategyId, versions }: { strategyId: number; versions: number[] }) {
  const router = useRouter();
  const start = useStartBacktest();
  const [version, setVersion] = useState(String(versions[0]));
  const [fillMode, setFillMode] = useState<"next_open" | "signal_close">("next_open");
  const [benchmark, setBenchmark] = useState("NSE:NIFTY50");
  return (
    <Card>
      <CardHeader>
        <CardTitle>Run a backtest</CardTitle>
        <CardDescription>Runs in the background; you can leave the page.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <div className="grid gap-3">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="run-version">Version</Label>
            <NativeSelect
              id="run-version"
              value={version}
              onChange={(e) => setVersion(e.target.value)}
            >
              {versions.map((v, i) => (
                <option key={v} value={v}>
                  v{v}
                  {i === 0 ? " (latest)" : ""}
                </option>
              ))}
            </NativeSelect>
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="run-fill">Fills</Label>
            <NativeSelect
              id="run-fill"
              value={fillMode}
              onChange={(e) => setFillMode(e.target.value as typeof fillMode)}
            >
              <option value="next_open">Next bar open (default)</option>
              <option value="signal_close">Signal-bar close (optimistic)</option>
            </NativeSelect>
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="run-bench">Benchmark</Label>
            <NativeSelect
              id="run-bench"
              value={benchmark}
              onChange={(e) => setBenchmark(e.target.value)}
            >
              <option value="NSE:NIFTY50">NIFTY 50</option>
              <option value="">None</option>
            </NativeSelect>
          </div>
        </div>
        {start.error && <ErrorNote error={start.error} />}
        <Button
          className="self-start"
          disabled={start.isPending}
          onClick={() =>
            start.mutate(
              {
                strategy_id: strategyId,
                version: Number(version),
                fill_mode: fillMode,
                benchmark: benchmark || null,
              },
              { onSuccess: (run) => router.push(`/backtests/${run.id}`) },
            )
          }
        >
          <Play aria-hidden /> {start.isPending ? "Queuing…" : "Run backtest"}
        </Button>
      </CardContent>
    </Card>
  );
}

export function StrategyDetail() {
  const params = useParams<{ id: string }>();
  const id = Number(params.id);
  const router = useRouter();
  const client = useQueryClient();
  const strategy = useStrategy(id);
  const versions = useVersions(id);
  const [shown, setShown] = useState<number | null>(null);
  const [editing, setEditing] = useState(false);
  const remove = useDeleteStrategy();
  const latest = strategy.data?.latest_version ?? null;
  const viewed = useVersion(id, shown !== null && shown !== latest ? shown : null);

  if (strategy.error) return <ErrorNote error={strategy.error} />;
  if (!strategy.data || !versions.data) return <Skeleton className="h-96" />;

  const s = strategy.data;
  const spec = (shown !== null && shown !== latest ? viewed.data?.spec : s.spec) as
    Spec | undefined;

  return (
    <>
      <PageHeader
        title={
          <span className="flex flex-wrap items-center gap-2">
            {s.name} <Badge variant="outline">v{s.latest_version}</Badge>
          </span>
        }
        description={s.description || undefined}
        actions={
          <>
            <Button variant="outline" onClick={() => setEditing((e) => !e)}>
              <Pencil aria-hidden /> {editing ? "Cancel edit" : "Edit JSON"}
            </Button>
            <Button
              variant="outline"
              disabled={remove.isPending}
              onClick={() => {
                if (confirm(`Delete “${s.name}” with all its versions and backtests?`)) {
                  remove.mutate(id, { onSuccess: () => router.replace("/strategies") });
                }
              }}
            >
              <Trash2 aria-hidden /> Delete
            </Button>
          </>
        }
      />

      <div className="flex flex-col gap-6">
        {editing ? (
          <Card>
            <CardHeader>
              <CardTitle>Edit spec</CardTitle>
              <CardDescription>Saving creates version {s.latest_version + 1}.</CardDescription>
            </CardHeader>
            <CardContent>
              <SpecEditor
                initial={JSON.stringify(canonicalSpec(s.spec), null, 2)}
                submitLabel="Save new version"
                onSubmit={async (next) => {
                  await call(
                    api.PUT("/strategies/{strategy_id}", {
                      params: { path: { strategy_id: id } },
                      body: { spec: next },
                    }),
                  );
                  await client.invalidateQueries({ queryKey: keys.strategy(id) });
                  await client.invalidateQueries({ queryKey: keys.strategies });
                  setEditing(false);
                  setShown(null);
                }}
              />
            </CardContent>
          </Card>
        ) : (
          <div className="grid gap-6 lg:grid-cols-[1fr_380px]">
            <Card>
              <CardHeader className="flex flex-row items-center justify-between gap-2">
                <CardTitle>Spec</CardTitle>
                <NativeSelect
                  aria-label="Version shown"
                  value={shown ?? s.latest_version}
                  onChange={(e) => setShown(Number(e.target.value))}
                >
                  {versions.data.map((v) => (
                    <option key={v.version} value={v.version}>
                      v{v.version}
                      {v.version === s.latest_version ? " (latest)" : ""}
                    </option>
                  ))}
                </NativeSelect>
              </CardHeader>
              <CardContent className="flex flex-col gap-4">
                {spec ? (
                  <>
                    <SpecFacts spec={spec} />
                    <pre className="bg-muted max-h-[480px] overflow-auto rounded-lg p-3 text-xs">
                      {JSON.stringify(canonicalSpec(spec), null, 2)}
                    </pre>
                  </>
                ) : (
                  <Skeleton className="h-64" />
                )}
              </CardContent>
            </Card>
            <RunForm
              key={s.latest_version}
              strategyId={id}
              versions={versions.data.map((v) => v.version)}
            />
          </div>
        )}

        <section className="flex flex-col gap-3">
          <h2 className="text-lg font-semibold">Backtests</h2>
          <BacktestsTable strategyId={id} />
        </section>
      </div>
    </>
  );
}
