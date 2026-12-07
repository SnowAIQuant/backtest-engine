"use client";

import { CheckCircle2, FileUp, TriangleAlert, Wand2 } from "lucide-react";
import { useRef, useState } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { api, ApiError, call, type Problem } from "@/lib/api/client";
import { EXAMPLE_SPEC } from "@/lib/example-spec";

type Outcome =
  | { kind: "idle" }
  | { kind: "parse-error"; message: string }
  | { kind: "checked"; errors: Problem[]; warnings: Problem[] }
  | { kind: "error"; message: string };

export function parseJson(text: string): { value?: Record<string, unknown>; error?: string } {
  try {
    const value: unknown = JSON.parse(text);
    if (!value || typeof value !== "object" || Array.isArray(value)) {
      return { error: "The spec must be a JSON object." };
    }
    return { value: value as Record<string, unknown> };
  } catch (e) {
    return { error: `Not valid JSON: ${(e as Error).message}` };
  }
}

function ProblemList({ items, tone }: { items: Problem[]; tone: "error" | "warning" }) {
  return (
    <ul className="mt-1 flex flex-col gap-1 text-sm">
      {items.map((p, i) => (
        <li key={i}>
          <code
            className={tone === "error" ? "text-destructive" : "text-amber-700 dark:text-amber-400"}
          >
            {p.location || "(spec)"}
          </code>
          <span className="text-muted-foreground">: </span>
          {p.message}
        </li>
      ))}
    </ul>
  );
}

/**
 * Paste or upload a strategy spec as JSON, validate it against the API, then submit it.
 * `onSubmit` throws an ApiError with problems when the server rejects the spec.
 */
export function SpecEditor({
  initial,
  submitLabel,
  onSubmit,
}: {
  initial?: string;
  submitLabel: string;
  onSubmit: (spec: Record<string, unknown>) => Promise<void>;
}) {
  const [text, setText] = useState(initial ?? "");
  const [outcome, setOutcome] = useState<Outcome>({ kind: "idle" });
  const [busy, setBusy] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  async function validate(): Promise<Record<string, unknown> | null> {
    const parsed = parseJson(text);
    if (!parsed.value) {
      setOutcome({ kind: "parse-error", message: parsed.error ?? "invalid JSON" });
      return null;
    }
    const out = await call(api.POST("/strategies/validate", { body: { spec: parsed.value } }));
    setOutcome({ kind: "checked", errors: out.errors, warnings: out.warnings });
    return out.valid ? parsed.value : null;
  }

  async function run(action: "validate" | "submit") {
    setBusy(true);
    try {
      const spec = await validate();
      if (spec && action === "submit") await onSubmit(spec);
    } catch (e) {
      if (e instanceof ApiError && e.problems.length) {
        setOutcome({ kind: "checked", errors: e.problems, warnings: [] });
      } else {
        setOutcome({ kind: "error", message: e instanceof Error ? e.message : "request failed" });
      }
    } finally {
      setBusy(false);
    }
  }

  async function onFile(file: File | undefined) {
    if (!file) return;
    setText(await file.text());
    setOutcome({ kind: "idle" });
    if (fileRef.current) fileRef.current.value = "";
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap gap-2">
        <Button variant="outline" size="sm" onClick={() => fileRef.current?.click()}>
          <FileUp aria-hidden /> Upload .json
        </Button>
        <input
          ref={fileRef}
          type="file"
          accept="application/json,.json"
          className="hidden"
          onChange={(e) => void onFile(e.target.files?.[0])}
        />
        <Button
          variant="outline"
          size="sm"
          onClick={() => {
            setText(JSON.stringify(EXAMPLE_SPEC, null, 2));
            setOutcome({ kind: "idle" });
          }}
        >
          <Wand2 aria-hidden /> Load example
        </Button>
      </div>
      <Textarea
        aria-label="Strategy spec JSON"
        value={text}
        onChange={(e) => {
          setText(e.target.value);
          setOutcome({ kind: "idle" });
        }}
        placeholder='{ "spec_version": "1.0", … }'
        spellCheck={false}
        className="min-h-[420px] font-mono text-xs leading-relaxed"
      />

      {outcome.kind === "parse-error" && (
        <Alert variant="destructive">
          <TriangleAlert aria-hidden />
          <AlertTitle>Can’t read the JSON</AlertTitle>
          <AlertDescription>{outcome.message}</AlertDescription>
        </Alert>
      )}
      {outcome.kind === "error" && (
        <Alert variant="destructive">
          <TriangleAlert aria-hidden />
          <AlertTitle>Request failed</AlertTitle>
          <AlertDescription>{outcome.message}</AlertDescription>
        </Alert>
      )}
      {outcome.kind === "checked" && outcome.errors.length > 0 && (
        <Alert variant="destructive">
          <TriangleAlert aria-hidden />
          <AlertTitle>
            {outcome.errors.length} problem{outcome.errors.length === 1 ? "" : "s"} to fix
          </AlertTitle>
          <AlertDescription>
            <ProblemList items={outcome.errors} tone="error" />
          </AlertDescription>
        </Alert>
      )}
      {outcome.kind === "checked" && outcome.errors.length === 0 && (
        <Alert>
          <CheckCircle2 aria-hidden />
          <AlertTitle>The spec is valid</AlertTitle>
          {outcome.warnings.length > 0 && (
            <AlertDescription>
              <ProblemList items={outcome.warnings} tone="warning" />
            </AlertDescription>
          )}
        </Alert>
      )}

      <div className="flex gap-2">
        <Button
          variant="outline"
          disabled={busy || !text.trim()}
          onClick={() => void run("validate")}
        >
          Validate
        </Button>
        <Button disabled={busy || !text.trim()} onClick={() => void run("submit")}>
          {busy ? "Working…" : submitLabel}
        </Button>
      </div>
    </div>
  );
}
