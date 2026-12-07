"use client";

import { CheckCircle2, CircleDashed, Loader2, Save, TriangleAlert } from "lucide-react";
import { useCallback, useRef, useState } from "react";

import { RuleBuilder } from "@/components/builder/rule-builder";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import { useDebounced } from "@/hooks/use-debounced";
import { ApiError, type Problem } from "@/lib/api/client";
import { useIndicators, useValidation } from "@/lib/queries";
import { jsonEqual } from "@/lib/spec/equal";
import type { Indicator } from "@/lib/spec/model";
import type { JsonObject } from "@/lib/spec/path";
import { summarize } from "@/lib/spec/summary";
import { canonicalSpec } from "@/lib/spec-order";
import { cn } from "@/lib/utils";

export type BuilderState = { spec: JsonObject; valid: boolean; dirty: boolean };

/** Scroll to and focus the control for `path` in `root`, or its closest rendered ancestor. */
function jumpTo(root: HTMLElement | null, path: Problem["path"]) {
  if (!root) return;
  for (let n = path.length; n >= 0; n--) {
    const key = CSS.escape(JSON.stringify(path.slice(0, n)));
    const el =
      root.querySelector<HTMLElement>(`[data-field="${key}"]`) ??
      root.querySelector<HTMLElement>(`[data-path="${key}"]`);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "center" });
      if (el instanceof HTMLInputElement || el instanceof HTMLSelectElement) {
        el.focus({ preventScroll: true });
      }
      return;
    }
  }
}

function ProblemList({
  items,
  tone,
  root,
}: {
  items: Problem[];
  tone: "error" | "warning";
  root: React.RefObject<HTMLDivElement | null>;
}) {
  return (
    <ul className="flex flex-col gap-1 text-xs">
      {items.map((p, i) => (
        <li key={i}>
          <button
            type="button"
            className="text-left hover:underline"
            onClick={() => jumpTo(root.current, p.path)}
          >
            <code
              className={
                tone === "error" ? "text-destructive" : "text-amber-700 dark:text-amber-400"
              }
            >
              {p.location || "(spec)"}
            </code>{" "}
            {p.message}
          </button>
        </li>
      ))}
    </ul>
  );
}

function JsonTab({ spec, onChange }: { spec: JsonObject; onChange: (s: JsonObject) => void }) {
  const [text, setText] = useState(() => JSON.stringify(canonicalSpec(spec), null, 2));
  const [error, setError] = useState<string | null>(null);
  return (
    <div className="flex flex-col gap-2">
      <Textarea
        aria-label="Strategy spec JSON"
        value={text}
        spellCheck={false}
        className="min-h-[640px] font-mono text-xs leading-relaxed"
        onChange={(e) => {
          setText(e.target.value);
          try {
            const v: unknown = JSON.parse(e.target.value);
            if (!v || typeof v !== "object" || Array.isArray(v))
              throw new Error("the spec must be a JSON object");
            setError(null);
            onChange(v as JsonObject);
          } catch (err) {
            setError((err as Error).message);
          }
        }}
      />
      {error && (
        <p className="text-destructive text-sm" role="alert">
          Not applied, the JSON doesn’t parse: {error}
        </p>
      )}
    </div>
  );
}

/**
 * The rule builder with a live summary, server validation (debounced) and save. The draft is
 * the spec JSON itself; the form and the JSON tab are two views of the same object.
 */
export function StrategyBuilder({
  initial,
  saved,
  saveLabel,
  onSave,
  side,
  banner,
}: {
  initial: JsonObject;
  /** The last saved spec, to tell whether there are unsaved changes. */
  saved?: JsonObject;
  saveLabel: string;
  onSave: (spec: JsonObject) => Promise<unknown>;
  /** More panels for the side column (run form, versions), given the current state. */
  side?: (state: BuilderState & { save: () => Promise<unknown> }) => React.ReactNode;
  banner?: React.ReactNode;
}) {
  const [spec, setSpec] = useState(initial);
  const [tab, setTab] = useState<"form" | "json">("form");
  const root = useRef<HTMLDivElement>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<{ message: string; problems: Problem[] } | null>(null);
  const indicators = useIndicators();
  const settled = useDebounced(spec, 500);
  const validation = useValidation(settled);
  const checking = settled !== spec || validation.isFetching;
  const result = validation.data;
  const errors = saveError?.problems.length ? saveError.problems : (result?.errors ?? []);
  const valid = !!result?.valid && !checking;
  const dirty = saved ? !jsonEqual(spec, saved) : true;

  const change = useCallback((fn: (prev: JsonObject) => JsonObject) => {
    setSaveError(null);
    setSpec(fn);
  }, []);

  /** Saves the draft; resolves to onSave's result, or null when the save failed. */
  async function save(): Promise<unknown> {
    setSaving(true);
    setSaveError(null);
    try {
      return await onSave(spec);
    } catch (e) {
      setSaveError({
        message: e instanceof Error ? e.message : "save failed",
        problems: e instanceof ApiError ? e.problems : [],
      });
      return null;
    } finally {
      setSaving(false);
    }
  }

  const summary = summarize(spec);

  return (
    <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_380px]">
      <div ref={root} className="flex min-w-0 flex-col gap-4">
        {banner}
        <div
          role="tablist"
          aria-label="Editor"
          className="bg-muted inline-flex self-start rounded-lg p-0.5"
        >
          {(["form", "json"] as const).map((t) => (
            <button
              key={t}
              role="tab"
              type="button"
              aria-selected={tab === t}
              onClick={() => setTab(t)}
              className={cn(
                "rounded-md px-3 py-1 text-sm",
                tab === t ? "bg-background shadow-sm" : "text-muted-foreground",
              )}
            >
              {t === "form" ? "Builder" : "JSON"}
            </button>
          ))}
        </div>
        {tab === "form" ? (
          <RuleBuilder
            spec={spec}
            onChange={change}
            indicators={(indicators.data ?? []) as Indicator[]}
            problems={errors}
          />
        ) : (
          <JsonTab spec={spec} onChange={(s) => change(() => s)} />
        )}
      </div>

      <div className="flex flex-col gap-4 xl:sticky xl:top-4">
        <Card>
          <CardHeader>
            <CardTitle>Summary</CardTitle>
          </CardHeader>
          <CardContent>
            <dl className="flex flex-col gap-2 text-sm" aria-live="polite" data-testid="summary">
              {summary.map((l, i) => (
                <div key={i} className="grid grid-cols-[3.5rem_minmax(0,1fr)] gap-2">
                  <dt className="text-muted-foreground text-xs leading-5">{l.label}</dt>
                  <dd className="break-words">{l.text}</dd>
                </div>
              ))}
            </dl>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="flex flex-col gap-3">
            <div className="flex items-center gap-2 text-sm" role="status">
              {checking || !result ? (
                <>
                  <Loader2 aria-hidden className="size-4 animate-spin" /> Checking…
                </>
              ) : errors.length ? (
                <>
                  <TriangleAlert aria-hidden className="text-destructive size-4" />
                  {errors.length} problem{errors.length === 1 ? "" : "s"} to fix
                </>
              ) : (
                <>
                  <CheckCircle2 aria-hidden className="size-4 text-emerald-600" /> Valid
                </>
              )}
              {!dirty && (
                <span className="text-muted-foreground ml-auto inline-flex items-center gap-1 text-xs">
                  <CircleDashed aria-hidden className="size-3" /> No unsaved changes
                </span>
              )}
            </div>
            {validation.error && (
              <p className="text-destructive text-xs">
                Validation request failed: {validation.error.message}
              </p>
            )}
            {errors.length > 0 && <ProblemList items={errors} tone="error" root={root} />}
            {!!result?.warnings.length && (
              <ProblemList items={result.warnings} tone="warning" root={root} />
            )}
            {saveError && !saveError.problems.length && (
              <p className="text-destructive text-sm" role="alert">
                {saveError.message}
              </p>
            )}
            <Button
              onClick={() => void save()}
              disabled={saving || !dirty || (!!result && !result.valid && !checking)}
            >
              <Save aria-hidden /> {saving ? "Saving…" : saveLabel}
            </Button>
          </CardContent>
        </Card>

        {side?.({ spec, valid, dirty, save })}
      </div>
    </div>
  );
}
