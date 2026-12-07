"use client";

import { Play } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { NativeSelect } from "@/components/native-select";
import { ErrorNote } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { useStartBacktest } from "@/lib/queries";

/**
 * Starts a backtest of the latest saved version. With unsaved changes it saves first
 * (`save` resolves to the saved strategy, or null when saving failed).
 */
export function RunCard({
  strategyId,
  dirty,
  valid,
  save,
}: {
  strategyId: number | null;
  dirty: boolean;
  valid: boolean;
  save: () => Promise<unknown>;
}) {
  const router = useRouter();
  const start = useStartBacktest();
  const [fillMode, setFillMode] = useState<"next_open" | "signal_close">("next_open");
  const [benchmark, setBenchmark] = useState("NSE:NIFTY50");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function run() {
    setBusy(true);
    setError(null);
    try {
      let id = strategyId;
      let version: number | undefined;
      if (dirty || id === null) {
        const saved = (await save()) as { id: number; latest_version: number } | null;
        if (!saved) return;
        id = saved.id;
        version = saved.latest_version;
      }
      if (id === null) return;
      const created = await start.mutateAsync({
        strategy_id: id,
        version,
        fill_mode: fillMode,
        benchmark: benchmark || null,
      });
      router.push(`/backtests/${created.id}`);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Run a backtest</CardTitle>
        <CardDescription>
          {dirty
            ? "Saves your changes as a new version first."
            : "Runs the latest saved version in the background."}
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <div className="grid grid-cols-2 gap-3">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="run-fill">Fills</Label>
            <NativeSelect
              id="run-fill"
              value={fillMode}
              onChange={(e) => setFillMode(e.target.value as typeof fillMode)}
            >
              <option value="next_open">Next bar open</option>
              <option value="signal_close">Signal close (optimistic)</option>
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
        {error !== null && <ErrorNote error={error} />}
        <Button variant="outline" disabled={busy || (!valid && dirty)} onClick={() => void run()}>
          <Play aria-hidden /> {busy ? "Starting…" : dirty ? "Save & run backtest" : "Run backtest"}
        </Button>
      </CardContent>
    </Card>
  );
}
