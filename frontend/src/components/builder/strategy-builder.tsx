"use client";

import { CheckCircle2, CircleDashed, Loader2, Save, TriangleAlert } from "lucide-react";
import { useCallback, useRef, useState } from "react";

import { AiAssistant } from "@/components/ai/assistant";
import { AiReview } from "@/components/ai/review";
import { RuleBuilder } from "@/components/builder/rule-builder";
import { type VisualCache, VisualEditor } from "@/components/visual/visual-editor";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import { useDebounced } from "@/hooks/use-debounced";
import { type AiProposal, ApiError, type Problem } from "@/lib/api/client";
import { useIndicators, useValidation } from "@/lib/queries";
import { jumpTo } from "@/lib/spec/dom";
import { jsonEqual } from "@/lib/spec/equal";
import type { Indicator } from "@/lib/spec/model";
import type { JsonObject } from "@/lib/spec/path";
import { summarize } from "@/lib/spec/summary";
import { canonicalSpec } from "@/lib/spec-order";
import { cn } from "@/lib/utils";

export type BuilderState = { spec: JsonObject; valid: boolean; dirty: boolean };

type Proposal = AiProposal & { spec: JsonObject };

function asProposal(p: AiProposal | null | undefined): Proposal | null {
  return p?.status === "ok" && p.spec ? { ...p, spec: p.spec as JsonObject } : null;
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
  initialProposal,
}: {
  initial: JsonObject;
  /** The last saved spec, to tell whether there are unsaved changes. */
  saved?: JsonObject;
  saveLabel: string;
  onSave: (spec: JsonObject) => Promise<unknown>;
  /** More panels for the side column (run form, versions), given the current state. */
  side?: (state: BuilderState & { save: () => Promise<unknown> }) => React.ReactNode;
  banner?: React.ReactNode;
  /** A proposal written from scratch before the builder opened (new strategy page). */
  initialProposal?: AiProposal | null;
}) {
  const [spec, setSpec] = useState(initial);
  const [review, setReview] = useState<Proposal | null>(() => asProposal(initialProposal));
  // on a new strategy written by the AI, the draft is a blank placeholder until accepted
  const [placeholder, setPlaceholder] = useState(!!asProposal(initialProposal));
  const [tab, setTab] = useState<"rules" | "visual" | "json">("rules");
  // the visual tab's graph and undo history, kept while another tab is shown
  const [visualCache, setVisualCache] = useState<VisualCache | null>(null);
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

  const summary = summarize(review ? review.spec : spec);

  return (
    <div
      className={cn(
        "grid items-start gap-6",
        tab === "visual" && !review ? "grid-cols-1" : "xl:grid-cols-[minmax(0,1fr)_380px]",
      )}
    >
      <div ref={root} className="flex min-w-0 flex-col gap-4">
        {banner}
        <AiAssistant
          base={review ? review.spec : placeholder ? null : spec}
          reviewing={!!review}
          onProposal={(p) => setReview(asProposal(p))}
        />
        {review ? (
          <AiReview
            proposal={review}
            current={placeholder ? null : spec}
            indicators={(indicators.data ?? []) as Indicator[]}
            onAccept={() => {
              const next = review.spec;
              setReview(null);
              setPlaceholder(false);
              change(() => next);
            }}
            onDiscard={() => setReview(null)}
          />
        ) : (
          <>
            <div
              role="tablist"
              aria-label="Editor"
              className="bg-muted inline-flex self-start rounded-lg p-0.5"
            >
              {(
                [
                  ["rules", "Rules"],
                  ["visual", "Visual"],
                  ["json", "JSON"],
                ] as const
              ).map(([t, label]) => (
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
                  {label}
                </button>
              ))}
            </div>
            {tab === "rules" && (
              <RuleBuilder
                spec={spec}
                onChange={change}
                indicators={(indicators.data ?? []) as Indicator[]}
                problems={errors}
              />
            )}
            {tab === "visual" && (
              <VisualEditor
                spec={spec}
                onChange={(s) => change(() => s)}
                indicators={(indicators.data ?? []) as Indicator[]}
                problems={errors}
                cache={visualCache}
                onCache={setVisualCache}
              />
            )}
            {tab === "json" && <JsonTab spec={spec} onChange={(s) => change(() => s)} />}
          </>
        )}
      </div>

      <div
        className={cn(
          "gap-4",
          tab === "visual" && !review
            ? "grid items-start md:grid-cols-2 2xl:grid-cols-4"
            : "flex flex-col xl:sticky xl:top-4",
        )}
      >
        <Card>
          <CardHeader>
            <CardTitle>{review ? "Summary of the proposal" : "Summary"}</CardTitle>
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
            {review && (
              <p className="text-muted-foreground text-xs">
                Accept or discard the AI proposal before saving or running.
              </p>
            )}
            <Button
              onClick={() => void save()}
              disabled={!!review || saving || !dirty || (!!result && !result.valid && !checking)}
            >
              <Save aria-hidden /> {saving ? "Saving…" : saveLabel}
            </Button>
          </CardContent>
        </Card>

        <fieldset disabled={!!review} className="contents">
          {side?.({ spec, valid, dirty, save })}
        </fieldset>
      </div>
    </div>
  );
}
