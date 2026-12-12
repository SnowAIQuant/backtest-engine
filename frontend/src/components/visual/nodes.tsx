"use client";

import { Handle, type NodeProps, Position } from "@xyflow/react";
import { AlertTriangle } from "lucide-react";
import { memo, useMemo } from "react";

import { BuilderContext, groupProblems } from "@/components/builder/context";
import { FieldProblems, SelectField, TextField } from "@/components/builder/fields";
import { OperandEditor } from "@/components/builder/operand";
import { SessionSection, SizingSection, StopsSection } from "@/components/builder/sections";
import { useVisual } from "@/components/visual/context";
import { logicHandleCount, switchLogic } from "@/lib/graph/connect";
import type { GraphNode, NodeKind } from "@/lib/graph/types";
import { OPS } from "@/lib/spec/model";
import {
  isObject,
  type Json,
  type JsonObject,
  type Path,
  setIn,
  startsWith,
} from "@/lib/spec/path";
import { cn } from "@/lib/utils";

type Props = NodeProps & { data: { value: Json }; type: NodeKind };

const TONE: Record<string, string> = {
  value: "border-t-sky-500",
  condition: "border-t-violet-500",
  sink: "border-t-emerald-600",
  settings: "border-t-amber-500",
  raw: "border-t-zinc-400",
};

/** Problems listed at the bottom of a node: structural ones, and server ones not shown inline. */
function Problems({ id, show }: { id: string; show: (rest: Path) => boolean }) {
  const { serverProblems, graphProblems } = useVisual();
  const items = [
    ...(graphProblems.get(id) ?? []),
    ...(serverProblems.get(id) ?? [])
      .filter((p) => show(p.rest))
      .map((p) => (p.rest.length ? `${p.rest.join(".")}: ${p.message}` : p.message)),
  ];
  if (!items.length) return null;
  return (
    <ul className="text-destructive flex flex-col gap-1 border-t px-3 py-2 text-xs" role="alert">
      {items.map((m, i) => (
        <li key={i} className="flex gap-1">
          <AlertTriangle aria-hidden className="mt-0.5 size-3 shrink-0" />
          {m}
        </li>
      ))}
    </ul>
  );
}

function Shell({
  id,
  title,
  tone,
  selected,
  children,
  inputs = [],
  output,
  className,
  show = (rest) => rest.length === 0,
}: {
  id: string;
  title: string;
  tone: keyof typeof TONE;
  selected?: boolean;
  children?: React.ReactNode;
  inputs?: { id: string; label: string }[];
  output?: boolean;
  className?: string;
  show?: (rest: Path) => boolean;
}) {
  const { serverProblems, graphProblems } = useVisual();
  const broken = (graphProblems.get(id)?.length ?? 0) + (serverProblems.get(id)?.length ?? 0) > 0;
  return (
    <div
      className={cn(
        "bg-card text-card-foreground w-full rounded-xl border border-t-4 text-sm shadow-sm",
        TONE[tone],
        selected && "ring-ring/60 ring-2",
        broken && "border-destructive/60",
        className,
      )}
    >
      <div className="flex items-center justify-between gap-2 px-3 pt-2 pb-1">
        <span className="text-xs font-semibold tracking-wide uppercase">{title}</span>
        {broken && (
          <AlertTriangle aria-label="Has problems" className="text-destructive size-3.5" />
        )}
      </div>
      {inputs.length > 0 && (
        <div className="flex flex-col gap-2 px-3 pb-1">
          {inputs.map((h) => (
            <div key={h.id} className="relative flex h-5 items-center text-xs">
              <Handle
                type="target"
                id={h.id}
                position={Position.Left}
                className="!border-background !-left-[19px] !size-3 !border-2 !bg-violet-500 data-[accepts=value]:!bg-sky-500"
                data-accepts={
                  tone === "condition" && h.id.match(/left|right/) ? "value" : "condition"
                }
                aria-label={`${title} input ${h.label}`}
              />
              <span className="text-muted-foreground">{h.label}</span>
            </div>
          ))}
        </div>
      )}
      {children && <div className="nodrag nowheel cursor-default px-3 pb-3">{children}</div>}
      {output && (
        <Handle
          type="source"
          id="out"
          position={Position.Right}
          className={cn(
            "!border-background !size-3 !border-2",
            tone === "value" ? "!bg-sky-500" : "!bg-violet-500",
          )}
          aria-label={`${title} output`}
        />
      )}
      <Problems id={id} show={show} />
    </div>
  );
}

/**
 * Lets a node reuse the Rules form controls: they edit `value` (the node's spec fragment)
 * through the same path-based context, and show server problems at their paths.
 */
function NodeFields({
  id,
  value,
  children,
}: {
  id: string;
  value: Json;
  children: React.ReactNode;
}) {
  const { setValue, indicators, idPrefix, serverProblems } = useVisual();
  const ctx = useMemo(
    () => ({
      idPrefix: `${idPrefix}-${id}`,
      spec: (isObject(value) ? value : {}) as JsonObject,
      indicators,
      problems: groupProblems(
        (serverProblems.get(id) ?? []).map((p) => ({
          path: [...p.rest],
          location: p.location,
          message: p.message,
        })),
      ),
      update: (path: Path, v: unknown) =>
        setValue(id, setIn(value, path, v) as Json, JSON.stringify(path)),
      edit: (fn: (s: JsonObject) => JsonObject) =>
        setValue(id, fn((isObject(value) ? value : {}) as JsonObject)),
    }),
    [id, value, setValue, indicators, idPrefix, serverProblems],
  );
  return <BuilderContext value={ctx}>{children}</BuilderContext>;
}

const OperandNode = memo(function OperandNode({ id, data, type, selected }: Props) {
  const title = type === "price" ? "Price" : type === "indicator" ? "Indicator" : "Number";
  return (
    <Shell
      id={id}
      title={title}
      tone="value"
      output
      selected={selected}
      className="w-64"
      show={() => false}
    >
      <NodeFields id={id} value={data.value}>
        <OperandEditor path={[]} side="left" label={title} />
      </NodeFields>
    </Shell>
  );
});

const CompareNode = memo(function CompareNode({ id, data, selected }: Props) {
  return (
    <Shell
      id={id}
      title="Compare"
      tone="condition"
      output
      selected={selected}
      className="w-52"
      inputs={[
        { id: "left", label: "left" },
        { id: "right", label: "right" },
      ]}
      show={(rest) => !(rest.length === 1 && rest[0] === "op")}
    >
      <NodeFields id={id} value={data.value}>
        <SelectField path={["op"]} label="Comparison" inline options={OPS} />
      </NodeFields>
    </Shell>
  );
});

const LogicNode = memo(function LogicNode({ id, data, selected, type }: Props) {
  const { graph, setValue } = useVisual();
  const node = { id, type, data, position: { x: 0, y: 0 } } as GraphNode;
  const kind = isObject(data.value) ? String(data.value.type) : "all";
  const count = logicHandleCount(graph, node);
  const word = kind === "any" ? "OR" : kind === "not" ? "NOT" : "AND";
  return (
    <Shell
      id={id}
      title={word}
      tone="condition"
      output
      selected={selected}
      className="w-44"
      inputs={Array.from({ length: count }, (_, i) => ({
        id: `in-${i}`,
        label: kind === "not" ? "condition" : i === count - 1 ? "+ add" : `#${i + 1}`,
      }))}
      show={() => true}
    >
      <div role="radiogroup" aria-label="Logic" className="bg-muted inline-flex rounded-md p-0.5">
        {(["all", "any", "not"] as const).map((t) => (
          <button
            key={t}
            type="button"
            role="radio"
            aria-checked={kind === t}
            onClick={() => setValue(id, switchLogic(data.value, t))}
            className={cn(
              "rounded px-2 py-0.5 text-xs font-medium",
              kind === t ? "bg-background shadow-sm" : "text-muted-foreground",
            )}
          >
            {t === "all" ? "AND" : t === "any" ? "OR" : "NOT"}
          </button>
        ))}
      </div>
    </Shell>
  );
});

const EntryLongNode = memo(function EntryLongNode({ id, selected }: Props) {
  return (
    <Shell
      id={id}
      title="Entry long"
      tone="sink"
      selected={selected}
      className="w-44"
      inputs={[{ id: "in", label: "buy when" }]}
      show={() => true}
    />
  );
});

const EntryShortNode = memo(function EntryShortNode({ id, selected }: Props) {
  return (
    <Shell
      id={id}
      title="Entry short"
      tone="sink"
      selected={selected}
      className="w-44"
      inputs={[{ id: "in", label: "short when" }]}
      show={() => true}
    />
  );
});

const ExitNode = memo(function ExitNode({ id, selected }: Props) {
  return (
    <Shell
      id={id}
      title="Exit"
      tone="sink"
      selected={selected}
      className="w-44"
      inputs={[
        { id: "long", label: "sell long when" },
        { id: "short", label: "cover short when" },
      ]}
      show={() => true}
    />
  );
});

// server problems the settings node shows next to a field; the rest are listed at its bottom
const INLINE_PREFIXES: Path[] = [
  ["metadata", "name"],
  ["exit", "stop_loss"],
  ["exit", "target"],
  ["exit", "trailing_stop"],
  ["exit", "time_exit"],
  ["exit", "square_off_time"],
  ["sizing"],
  ["session"],
];
const INLINE_EXACT = ['["exit"]', '["metadata"]'];
const shownInline = (rest: Path) =>
  INLINE_EXACT.includes(JSON.stringify(rest)) || INLINE_PREFIXES.some((p) => startsWith(rest, p));

const SettingsNode = memo(function SettingsNode({ id, data, selected }: Props) {
  const v = isObject(data.value) ? data.value : {};
  const u = isObject(v.universe) ? v.universe : {};
  const symbols = Array.isArray(u.instruments)
    ? u.instruments.map((i) => (isObject(i) ? String(i.symbol) : "?")).join(", ")
    : "?";
  const bt = isObject(v.backtest) ? v.backtest : {};
  return (
    <Shell
      id={id}
      title="Settings"
      tone="settings"
      selected={selected}
      className="w-[360px]"
      show={(rest) => !shownInline(rest)}
    >
      <NodeFields id={id} value={data.value}>
        <div className="@container flex flex-col gap-4">
          <TextField path={["metadata", "name"]} label="Strategy name" />
          <p className="text-muted-foreground text-xs">
            {symbols} · {String(v.timeframe ?? "?")} ·{" "}
            {String(u.segment ?? "?").replace("equity_", "")} · {String(bt.start_date ?? "?")} →{" "}
            {String(bt.end_date ?? "?")}. Instruments and backtest settings are edited in the Rules
            tab.
          </p>
          <h4 className="text-xs font-semibold uppercase">Stops & targets</h4>
          <StopsSection />
          <h4 className="text-xs font-semibold uppercase">Sizing</h4>
          <SizingSection />
          <h4 className="text-xs font-semibold uppercase">Session</h4>
          <SessionSection />
          <FieldProblems path={["metadata"]} />
        </div>
      </NodeFields>
    </Shell>
  );
});

const RawNode = memo(function RawNode({ id, data, selected }: Props) {
  return (
    <Shell
      id={id}
      title="JSON"
      tone="raw"
      output
      selected={selected}
      className="w-60"
      show={() => true}
    >
      <pre className="bg-muted max-h-40 overflow-auto rounded p-2 text-[11px]">
        {JSON.stringify(data.value, null, 1)}
      </pre>
      <p className="text-muted-foreground mt-1 text-xs">
        Not a known node; edit it in the JSON tab.
      </p>
    </Shell>
  );
});

export const NODE_TYPES = {
  price: OperandNode,
  indicator: OperandNode,
  constant: OperandNode,
  compare: CompareNode,
  logic: LogicNode,
  entryLong: EntryLongNode,
  entryShort: EntryShortNode,
  exit: ExitNode,
  settings: SettingsNode,
  raw: RawNode,
};
