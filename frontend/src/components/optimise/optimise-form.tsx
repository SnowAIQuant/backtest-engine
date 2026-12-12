"use client";

import { Play } from "lucide-react";
import { useMemo, useState } from "react";

import { NativeSelect } from "@/components/native-select";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import type { OptimisationIn } from "@/lib/api/client";
import { date } from "@/lib/format";
import { type Candidate, candidateParams, countValues, defaultRange } from "@/lib/optimise/params";
import type { JsonObject } from "@/lib/spec/path";
import { useStartOptimisation } from "@/lib/queries";

export const OBJECTIVES = [
  ["sharpe", "Sharpe ratio"],
  ["cagr", "CAGR"],
  ["total_return", "Total return"],
  ["calmar", "Calmar ratio"],
] as const;

const MAX_RANGES = 4;
const MAX_TRIALS = 400; // the server's default limit (MAX_OPTIMISATION_TRIALS)

type Range = { start: string; stop: string; step: string };

function addDays(iso: string, days: number) {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

/** The holdout the server will reserve (same arithmetic as app/optimise/windows.py). */
export function holdoutDates(start: string, end: string, percent: number) {
  const days = Math.round((Date.parse(end) - Date.parse(start)) / 864e5) + 1;
  const held = Math.round((days * percent) / 100);
  if (percent <= 0 || held < 1) return null;
  return { start: addDays(end, 1 - held), end, days: held };
}

export function OptimiseForm({
  strategyId,
  version,
  spec,
  onStarted,
}: {
  strategyId: number;
  version: number;
  spec: JsonObject;
  onStarted: (id: number) => void;
}) {
  const candidates = useMemo(() => candidateParams(spec), [spec]);
  const [picked, setPicked] = useState<Record<string, Range>>({});
  const [objective, setObjective] = useState<OptimisationIn["objective"]>("sharpe");
  const [mode, setMode] = useState<"grid" | "walk_forward">("grid");
  const [windows, setWindows] = useState(4);
  const [inSample, setInSample] = useState(75);
  const [anchored, setAnchored] = useState(false);
  const [holdout, setHoldout] = useState(20);
  const start = useStartOptimisation();

  const bt = spec.backtest as { start_date: string; end_date: string };
  const held = holdoutDates(bt.start_date, bt.end_date, holdout);
  const chosen = candidates.filter((c) => picked[c.key]);
  const counts = chosen.map((c) => {
    const r = picked[c.key];
    return countValues(Number(r.start), Number(r.stop), Number(r.step));
  });
  const combos = counts.reduce((a, b) => a * b, chosen.length ? 1 : 0);
  const periods = mode === "walk_forward" ? windows : 1;
  const trials = combos * periods;
  const invalid = counts.some((n) => n === 0 || n > 50);

  function toggle(c: Candidate) {
    setPicked((prev) => {
      const next = { ...prev };
      if (next[c.key]) delete next[c.key];
      else {
        const r = defaultRange(c);
        next[c.key] = { start: String(r.start), stop: String(r.stop), step: String(r.step) };
      }
      return next;
    });
  }

  function submit() {
    start.mutate(
      {
        strategy_id: strategyId,
        version,
        objective,
        fill_mode: "next_open",
        holdout_percent: holdout,
        walk_forward:
          mode === "walk_forward" ? { windows, in_sample_percent: inSample, anchored } : null,
        ranges: chosen.map((c) => ({
          label: c.label,
          paths: c.paths,
          start: Number(picked[c.key].start),
          stop: Number(picked[c.key].stop),
          step: Number(picked[c.key].step),
        })),
      },
      { onSuccess: (o) => onStarted(o.id) },
    );
  }

  const groups = ["Indicators", "Numbers in rules", "Exits"] as const;
  return (
    <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_380px]">
      <Card>
        <CardHeader>
          <CardTitle>Parameters to vary</CardTitle>
          <CardDescription>
            Pick up to {MAX_RANGES}. Every combination is backtested. Two parameters give a heatmap;
            more combinations means more chances to find a lucky one.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-5">
          {candidates.length === 0 && (
            <p className="text-muted-foreground text-sm">This strategy has no numbers to vary.</p>
          )}
          {groups.map((g) => {
            const items = candidates.filter((c) => c.group === g);
            if (!items.length) return null;
            return (
              <fieldset key={g} className="flex flex-col gap-2">
                <legend className="mb-1 text-sm font-medium">{g}</legend>
                {items.map((c) => {
                  const r = picked[c.key];
                  const n = r ? countValues(Number(r.start), Number(r.stop), Number(r.step)) : 0;
                  const full = !r && chosen.length >= MAX_RANGES;
                  return (
                    <div
                      key={c.key}
                      className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-md border p-2"
                      data-testid="candidate"
                    >
                      <label className="flex min-w-56 flex-1 items-center gap-2 text-sm">
                        <input
                          type="checkbox"
                          checked={!!r}
                          disabled={full}
                          onChange={() => toggle(c)}
                        />
                        <span>
                          {c.label}{" "}
                          <span className="text-muted-foreground text-xs">
                            now {c.value} · {c.uses.join(", ")}
                            {c.paths.length > 1 && ` (${c.paths.length} places, varied together)`}
                          </span>
                        </span>
                      </label>
                      {r && (
                        <div className="flex items-center gap-1.5 text-xs">
                          {(["start", "stop", "step"] as const).map((k) => (
                            <label key={k} className="flex items-center gap-1">
                              <span className="text-muted-foreground">
                                {{ start: "from", stop: "to", step: "step" }[k]}
                              </span>
                              <Input
                                type="number"
                                aria-label={`${c.label} ${k}`}
                                className="h-7 w-20"
                                step="any"
                                value={r[k]}
                                onChange={(e) =>
                                  setPicked((p) => ({
                                    ...p,
                                    [c.key]: { ...p[c.key], [k]: e.target.value },
                                  }))
                                }
                              />
                            </label>
                          ))}
                          <span
                            className={
                              n === 0 || n > 50 ? "text-destructive" : "text-muted-foreground"
                            }
                          >
                            {n === 0 ? "invalid" : n > 50 ? "over 50 values" : `${n} values`}
                          </span>
                        </div>
                      )}
                    </div>
                  );
                })}
              </fieldset>
            );
          })}
        </CardContent>
      </Card>

      <div className="flex flex-col gap-4 xl:sticky xl:top-4">
        <Card>
          <CardHeader>
            <CardTitle>Method</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-3 text-sm">
            <div role="radiogroup" aria-label="Method" className="flex flex-col gap-1.5">
              <label className="flex items-start gap-2">
                <input
                  type="radio"
                  className="mt-1"
                  checked={mode === "grid"}
                  onChange={() => setMode("grid")}
                />
                <span>
                  Grid search
                  <span className="text-muted-foreground block text-xs">
                    Every combination over the whole period.
                  </span>
                </span>
              </label>
              <label className="flex items-start gap-2">
                <input
                  type="radio"
                  className="mt-1"
                  checked={mode === "walk_forward"}
                  onChange={() => setMode("walk_forward")}
                />
                <span>
                  Walk-forward
                  <span className="text-muted-foreground block text-xs">
                    Optimise on a window, test the winner on the next unseen stretch, roll forward.
                    Only the unseen stretches make up the result.
                  </span>
                </span>
              </label>
            </div>
            {mode === "walk_forward" && (
              <div className="grid grid-cols-2 gap-2">
                <label className="flex flex-col gap-1 text-xs">
                  Windows
                  <Input
                    type="number"
                    min={1}
                    max={12}
                    value={windows}
                    onChange={(e) => setWindows(Number(e.target.value))}
                  />
                </label>
                <label className="flex flex-col gap-1 text-xs">
                  In-sample share (%)
                  <Input
                    type="number"
                    min={50}
                    max={90}
                    value={inSample}
                    onChange={(e) => setInSample(Number(e.target.value))}
                  />
                </label>
                <label className="col-span-2 flex items-center gap-2 text-xs">
                  <input
                    type="checkbox"
                    checked={anchored}
                    onChange={(e) => setAnchored(e.target.checked)}
                  />
                  Anchored (each in-sample period starts at the beginning)
                </label>
              </div>
            )}
            <label className="flex flex-col gap-1 text-xs">
              Optimise for
              <NativeSelect
                value={objective}
                onChange={(e) => setObjective(e.target.value as OptimisationIn["objective"])}
              >
                {OBJECTIVES.map(([v, l]) => (
                  <option key={v} value={v}>
                    {l}
                  </option>
                ))}
              </NativeSelect>
            </label>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Holdout</CardTitle>
            <CardDescription>
              Data no optimisation run ever sees. Test the final parameters on it once, at the end.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-2 text-sm">
            <label className="flex items-center gap-2 text-xs">
              Keep back the last
              <Input
                type="number"
                aria-label="Holdout percent"
                className="h-7 w-16"
                min={0}
                max={50}
                value={holdout}
                onChange={(e) => setHoldout(Number(e.target.value))}
              />
              % of the period
            </label>
            <p className="text-muted-foreground text-xs" data-testid="holdout-dates">
              {held
                ? `${date(held.start)} – ${date(held.end)} (${held.days} days) stays hidden.`
                : "No holdout: every day is used for optimisation."}
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="flex flex-col gap-2 text-sm">
            <p data-testid="trial-count">
              {chosen.length === 0
                ? "Pick at least one parameter."
                : `${combos} combination${combos === 1 ? "" : "s"}${
                    periods > 1 ? ` × ${periods} windows` : ""
                  } = ${trials} backtest${trials === 1 ? "" : "s"}`}
            </p>
            {trials > MAX_TRIALS && (
              <p className="text-destructive text-xs">
                Over the limit of {MAX_TRIALS}. Use fewer values or windows.
              </p>
            )}
            {start.error && (
              <p role="alert" className="text-destructive text-xs">
                {start.error.message}
              </p>
            )}
            <Button
              onClick={submit}
              disabled={!chosen.length || invalid || trials > MAX_TRIALS || start.isPending}
            >
              <Play aria-hidden /> {start.isPending ? "Starting…" : "Start optimisation"}
            </Button>
            <p className="text-muted-foreground text-xs">
              Uses saved version v{version}. Backtests run in parallel in the background.
            </p>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
