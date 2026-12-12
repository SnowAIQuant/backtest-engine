"use client";

import { useQueryClient } from "@tanstack/react-query";
import { History, RotateCcw, SlidersHorizontal, Trash2 } from "lucide-react";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";

import { BacktestsTable } from "@/components/backtests/backtests-table";
import { StrategyBuilder } from "@/components/builder/strategy-builder";
import { LinkButton } from "@/components/link-button";
import { ErrorNote, PageHeader } from "@/components/page-header";
import { RunCard } from "@/components/strategies/run-card";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { api, call, type StrategyDetail as Detail } from "@/lib/api/client";
import { dateTime } from "@/lib/format";
import { keys, useDeleteStrategy, useStrategy, useVersions } from "@/lib/queries";
import type { JsonObject } from "@/lib/spec/path";

type Loaded = { version: number; spec: JsonObject };

function fetchVersion(id: number, version: number) {
  return call(
    api.GET("/strategies/{strategy_id}/versions/{version}", {
      params: { path: { strategy_id: id, version } },
    }),
  );
}

function VersionsCard({
  id,
  latest,
  open,
  onOpen,
  onRestore,
}: {
  id: number;
  latest: number;
  open: number;
  onOpen: (v: number) => void;
  onRestore: (v: number) => Promise<void>;
}) {
  const versions = useVersions(id);
  const [busy, setBusy] = useState<number | null>(null);
  const [error, setError] = useState<unknown>(null);
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <History aria-hidden className="size-4" /> Version history
        </CardTitle>
        <CardDescription>
          Every save is kept. Restoring copies an old version into a new one.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {versions.error && <ErrorNote error={versions.error} />}
        {error !== null && <ErrorNote error={error} />}
        <ol className="flex max-h-72 flex-col overflow-auto text-sm" aria-label="Versions">
          {(versions.data ?? []).map((v) => (
            <li key={v.version} className="flex items-center gap-2 border-b py-1.5 last:border-0">
              <span className="tabular w-8 font-medium">v{v.version}</span>
              <span className="text-muted-foreground min-w-0 flex-1 truncate text-xs">
                {dateTime(v.created_at)}
                {v.version === latest && " · latest"}
                {v.version === open && v.version !== latest && " · open"}
              </span>
              <Button
                variant="ghost"
                size="xs"
                disabled={v.version === open}
                onClick={() => onOpen(v.version)}
              >
                Open
              </Button>
              <Button
                variant="ghost"
                size="xs"
                aria-label={`Restore v${v.version}`}
                disabled={v.version === latest || busy !== null}
                onClick={() => {
                  if (!confirm(`Restore v${v.version}? It is saved as v${latest + 1}.`)) return;
                  setBusy(v.version);
                  setError(null);
                  onRestore(v.version)
                    .catch(setError)
                    .finally(() => setBusy(null));
                }}
              >
                <RotateCcw aria-hidden /> {busy === v.version ? "…" : "Restore"}
              </Button>
            </li>
          ))}
        </ol>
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
  const remove = useDeleteStrategy();
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);

  if (strategy.error) return <ErrorNote error={strategy.error} />;
  if (!strategy.data) return <Skeleton className="h-96" />;
  const s = strategy.data;
  const latestSpec = s.spec as JsonObject;
  // an older version opened from the history, unless a newer save has happened since
  const opened = loaded && loaded.version !== s.latest_version ? loaded : null;

  async function save(spec: JsonObject): Promise<Detail> {
    const out = await call(
      api.PUT("/strategies/{strategy_id}", {
        params: { path: { strategy_id: id } },
        body: { spec },
      }),
    );
    client.setQueryData(keys.strategy(id), out);
    await client.invalidateQueries({ queryKey: keys.versions(id) });
    await client.invalidateQueries({ queryKey: keys.strategies });
    setLoaded(null);
    return out;
  }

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
            <LinkButton variant="outline" href={`/strategies/${id}/optimise`}>
              <SlidersHorizontal aria-hidden /> Optimise
            </LinkButton>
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
      <div className="flex flex-col gap-8">
        <StrategyBuilder
          // a new saved version or an opened old one starts a fresh draft
          key={`${s.latest_version}:${opened?.version ?? "latest"}`}
          initial={opened?.spec ?? latestSpec}
          saved={latestSpec}
          saveLabel={`Save as v${s.latest_version + 1}`}
          onSave={save}
          banner={
            <>
              {loadError !== null && <ErrorNote error={loadError} />}
              {opened && (
                <Alert>
                  <History aria-hidden />
                  <AlertTitle>Viewing v{opened.version}</AlertTitle>
                  <AlertDescription>
                    Saving makes it v{s.latest_version + 1}, restoring it with any edits.{" "}
                    <button type="button" className="underline" onClick={() => setLoaded(null)}>
                      Back to v{s.latest_version}
                    </button>
                  </AlertDescription>
                </Alert>
              )}
            </>
          }
          side={({ valid, dirty, save: saveDraft }) => (
            <>
              <RunCard strategyId={id} dirty={dirty} valid={valid} save={saveDraft} />
              <VersionsCard
                id={id}
                latest={s.latest_version}
                open={opened?.version ?? s.latest_version}
                onOpen={(v) => {
                  setLoadError(null);
                  if (v === s.latest_version) return setLoaded(null);
                  fetchVersion(id, v)
                    .then((r) => setLoaded({ version: r.version, spec: r.spec as JsonObject }))
                    .catch(setLoadError);
                }}
                onRestore={async (v) => {
                  const r = await fetchVersion(id, v);
                  await save(r.spec as JsonObject);
                }}
              />
            </>
          )}
        />
        <section className="flex flex-col gap-3">
          <h2 className="text-lg font-semibold">Backtests</h2>
          <BacktestsTable strategyId={id} />
        </section>
      </div>
    </>
  );
}
