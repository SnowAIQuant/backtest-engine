"use client";

import { useState } from "react";

import { NativeSelect } from "@/components/native-select";
import { ErrorNote } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import type { KiteDownload, KiteDownloadIn } from "@/lib/api/client";
import { dateTime } from "@/lib/format";
import {
  useDisconnectKite,
  useKiteLogin,
  useKiteStatus,
  useLoadedInstruments,
  useStartKiteDownload,
} from "@/lib/queries";

const TIMEFRAMES = [
  ["1d", "Daily"],
  ["1h", "1 hour"],
  ["30m", "30 minutes"],
  ["15m", "15 minutes"],
  ["5m", "5 minutes"],
  ["3m", "3 minutes"],
  ["1m", "1 minute"],
] as const;

function DownloadProgress({ job }: { job: KiteDownload }) {
  const active = job.status === "queued" || job.status === "running";
  const failed = job.results.filter((r) => r.error);
  const ok = job.results.filter((r) => !r.error);
  return (
    <div className="flex flex-col gap-2 border-t pt-4" aria-live="polite" data-testid="kite-job">
      {active ? (
        <>
          <p>
            Downloading {job.current ?? "…"} ({job.results.length} of {job.total} done)
          </p>
          <div className="bg-muted h-2 rounded-full">
            <div
              className="h-2 rounded-full bg-[var(--viz-series-1)] transition-all"
              style={{ width: `${(100 * job.results.length) / job.total}%` }}
            />
          </div>
        </>
      ) : (
        <p>
          Last download ({dateTime(job.finished_at)}): {ok.length} of {job.total} symbols,{" "}
          {ok.reduce((n, r) => n + r.bars, 0).toLocaleString("en-IN")} bars.
        </p>
      )}
      {job.error && <ErrorNote error={new Error(job.error)} />}
      {failed.length > 0 && (
        <ul className="text-destructive list-disc pl-5 text-xs">
          {failed.map((r) => (
            <li key={r.symbol}>
              {r.symbol}: {r.error}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function DownloadForm({ running }: { running: boolean }) {
  const loaded = useLoadedInstruments();
  const start = useStartKiteDownload();
  const [typed, setTyped] = useState<string | null>(null);
  const [timeframe, setTimeframe] = useState<NonNullable<KiteDownloadIn["timeframe"]>>("1d");
  const [from, setFrom] = useState("2015-01-01");
  // until edited: everything already in the app, so one click brings it all up to date
  const symbols =
    typed ?? (loaded.data ?? []).map((i) => (i.exchange === "NSE" ? i.symbol : i.key)).join(", ");
  const list = symbols.split(",").flatMap((s) => s.trim() || []);
  return (
    <form
      className="flex flex-col gap-3 border-t pt-4"
      onSubmit={(e) => {
        e.preventDefault();
        start.mutate({ symbols: list, timeframe, start: from });
      }}
    >
      <label className="flex flex-col gap-1">
        Symbols, separated by commas
        <Input value={symbols} onChange={(e) => setTyped(e.target.value)} />
      </label>
      <div className="flex flex-wrap gap-3">
        <label className="flex flex-col gap-1">
          Bars
          <NativeSelect
            value={timeframe}
            onChange={(e) => setTimeframe(e.target.value as typeof timeframe)}
          >
            {TIMEFRAMES.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </NativeSelect>
        </label>
        <label className="flex flex-col gap-1">
          From
          <Input type="date" required value={from} onChange={(e) => setFrom(e.target.value)} />
        </label>
      </div>
      {start.error && <ErrorNote error={start.error} />}
      <Button
        type="submit"
        className="self-start"
        disabled={running || start.isPending || !list.length}
      >
        {running ? "Downloading…" : "Download prices"}
      </Button>
    </form>
  );
}

export function KiteCard() {
  const { data: kite, error } = useKiteStatus();
  const login = useKiteLogin();
  const disconnect = useDisconnectKite();
  const job = kite?.download;
  const running = job?.status === "queued" || job?.status === "running";
  return (
    <Card>
      <CardHeader>
        <CardTitle>Zerodha Kite</CardTitle>
        <CardDescription>
          Download price history with your Kite Connect subscription. This app never places orders.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4 text-sm">
        {error && <ErrorNote error={error} />}
        {kite && !kite.configured && (
          <p className="text-muted-foreground">
            Not set up on this server yet: add <code>KITE_API_KEY</code> and{" "}
            <code>KITE_API_SECRET</code> to <code>.env</code> and restart.
          </p>
        )}
        {kite?.configured && !kite.connected && (
          <>
            <p className="text-muted-foreground">
              You log in on Zerodha&apos;s own page. Kite ends every login around 6 AM, so connect
              again on days you want new data.
            </p>
            <Button
              className="self-start"
              disabled={login.isPending}
              onClick={() =>
                login.mutate(undefined, { onSuccess: ({ url }) => window.location.assign(url) })
              }
            >
              Connect Kite
            </Button>
          </>
        )}
        {login.error && <ErrorNote error={login.error} />}
        {kite?.connected && (
          <>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span>
                Connected as <strong>{kite.kite_user}</strong> until {dateTime(kite.expires_at)}
              </span>
              <Button
                variant="outline"
                size="sm"
                disabled={disconnect.isPending || running}
                onClick={() => disconnect.mutate()}
              >
                Disconnect
              </Button>
            </div>
            <DownloadForm running={running} />
          </>
        )}
        {job && <DownloadProgress job={job} />}
      </CardContent>
    </Card>
  );
}
