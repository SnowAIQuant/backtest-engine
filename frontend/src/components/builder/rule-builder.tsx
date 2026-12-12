"use client";

import { useId, useMemo } from "react";

import { BuilderContext, groupProblems, useAt } from "@/components/builder/context";
import { RuleEditor } from "@/components/builder/condition";
import { FieldProblems, TextField } from "@/components/builder/fields";
import {
  BacktestSection,
  InstrumentsSection,
  SessionSection,
  SizingSection,
  StopsSection,
} from "@/components/builder/sections";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { Problem } from "@/lib/api/client";
import type { Indicator } from "@/lib/spec/model";
import { type JsonObject, type Path, setIn } from "@/lib/spec/path";

function Section({
  n,
  title,
  description,
  path,
  children,
}: {
  n: number;
  title: string;
  description?: string;
  /** The top-level spec key the section edits (lets errors and AI notes point at it). */
  path?: string;
  children: React.ReactNode;
}) {
  return (
    <Card data-path={path ? JSON.stringify([path]) : undefined}>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <span className="bg-muted text-muted-foreground tabular inline-flex size-6 items-center justify-center rounded-full text-xs">
            {n}
          </span>
          {title}
        </CardTitle>
        {description && <CardDescription>{description}</CardDescription>}
      </CardHeader>
      <CardContent className="@container flex flex-col gap-5">{children}</CardContent>
    </Card>
  );
}

function SideRules({ kind }: { kind: "entry" | "exit" }) {
  const [segment] = useAt(["universe", "segment"]);
  const [entryLong] = useAt(["entry", "long"]);
  const [entryShort] = useAt(["entry", "short"]);
  const [rule] = useAt([kind, "short"]);
  const [longRule] = useAt([kind, "long"]);
  const intraday = segment === "equity_intraday";
  const showLong = kind === "entry" || entryLong !== undefined || longRule !== undefined;
  const showShort =
    kind === "entry"
      ? intraday || rule !== undefined
      : entryShort !== undefined || rule !== undefined;
  const text =
    kind === "entry"
      ? {
          long: [
            "Long entry",
            "Buy when this is true at a bar's close; the order fills at the next bar's open.",
            "Add long entry",
          ],
          short: [
            "Short entry",
            "Sell short when this is true (intraday only).",
            "Add short entry",
          ],
        }
      : {
          long: ["Long exit", "Sell a long position when this is true.", "Add long exit"],
          short: ["Short exit", "Buy back a short position when this is true.", "Add short exit"],
        };
  return (
    <>
      {showLong && (
        <RuleEditor
          path={[kind, "long"]}
          title={text.long[0]}
          description={text.long[1]}
          addLabel={text.long[2]}
        />
      )}
      {showShort && (
        <RuleEditor
          path={[kind, "short"]}
          title={text.short[0]}
          description={text.short[1]}
          addLabel={text.short[2]}
        />
      )}
      {kind === "entry" && !showShort && (
        <p className="text-muted-foreground text-xs">Short entries need the intraday segment.</p>
      )}
      {kind === "exit" && !showLong && !showShort && (
        <p className="text-muted-foreground text-xs">Add an entry rule first.</p>
      )}
      <FieldProblems path={[kind]} />
    </>
  );
}

/**
 * The no-code form. It reads and writes the spec JSON directly: every control is bound to a
 * path in `spec`, and a change replaces just that value (see lib/spec/path.ts).
 */
export function RuleBuilder({
  spec,
  onChange,
  indicators,
  problems,
}: {
  spec: JsonObject;
  onChange: (next: (prev: JsonObject) => JsonObject) => void;
  indicators: Indicator[];
  problems: Problem[];
}) {
  const idPrefix = "b" + useId().replace(/[^A-Za-z0-9_-]/g, "");
  const ctx = useMemo(
    () => ({
      idPrefix,
      spec,
      indicators,
      problems: groupProblems(problems),
      update: (path: Path, value: unknown) => onChange((s) => setIn(s, path, value)),
      edit: onChange,
    }),
    [idPrefix, spec, indicators, problems, onChange],
  );
  return (
    <BuilderContext value={ctx}>
      <div className="flex flex-col gap-6" data-builder>
        <Card>
          <CardContent className="grid gap-3 md:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
            <TextField path={["metadata", "name"]} label="Strategy name" />
            <TextField path={["metadata", "description"]} label="Description" optional />
            <FieldProblems path={["metadata"]} className="md:col-span-2" />
            <FieldProblems path={[]} className="md:col-span-2" />
          </CardContent>
        </Card>
        <Section n={1} path="universe" title="Instruments & timeframe">
          <InstrumentsSection />
        </Section>
        <Section
          n={2}
          path="entry"
          title="Entry conditions"
          description="Rules are checked at each bar's close, using only data up to that bar."
        >
          <SideRules kind="entry" />
        </Section>
        <Section
          n={3}
          path="exit"
          title="Exit conditions"
          description="Signal exits. Stops and targets below also close a trade; whichever comes first wins."
        >
          <SideRules kind="exit" />
        </Section>
        <Section
          n={4}
          title="Stops & targets"
          description="Distances are measured from the entry fill price."
        >
          <StopsSection />
        </Section>
        <Section
          n={5}
          path="sizing"
          title="Position sizing"
          description="Quantities round down to whole lots; no leverage."
        >
          <SizingSection />
        </Section>
        <Section
          n={6}
          path="session"
          title="Session rules"
          description="Intraday only: when signals count and how many trades a day."
        >
          <SessionSection />
        </Section>
        <Section n={7} path="backtest" title="Backtest settings">
          <BacktestSection />
        </Section>
      </div>
    </BuilderContext>
  );
}
