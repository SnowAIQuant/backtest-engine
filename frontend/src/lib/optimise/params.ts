/**
 * Numbers in a spec that an optimisation can vary. Identical indicator uses (same indicator,
 * params and source) are one parameter written at every place they appear, so "RSI(2) period"
 * changes the entry and the exit together.
 */
import { describeOperand } from "@/lib/spec/summary";
import { getIn, isObject, type Json, type JsonObject } from "@/lib/spec/path";

export type SpecPath = (string | number)[];

export type Candidate = {
  key: string;
  label: string;
  group: "Indicators" | "Numbers in rules" | "Exits";
  paths: SpecPath[];
  value: number;
  integer: boolean;
  /** Where it's used, for the label ("entry, exit"). */
  uses: string[];
};

const RULES: [SpecPath, string][] = [
  [["entry", "long"], "long entry"],
  [["entry", "short"], "short entry"],
  [["exit", "long"], "long exit"],
  [["exit", "short"], "short exit"],
];

const INTEGER_PARAMS = new Set([
  "period",
  "fast",
  "slow",
  "signal",
  "k_period",
  "k_smooth",
  "d_period",
  "minutes",
  "bars",
]);

function walk(node: Json, path: SpecPath, visit: (cmp: JsonObject, path: SpecPath) => void) {
  if (!isObject(node)) return;
  if (node.type === "compare") visit(node, path);
  else if (node.type === "not") walk(node.condition, [...path, "condition"], visit);
  else if (Array.isArray(node.conditions))
    node.conditions.forEach((c, i) => walk(c, [...path, "conditions", i], visit));
}

export function candidateParams(spec: JsonObject): Candidate[] {
  const byKey = new Map<string, Candidate>();
  const add = (c: Omit<Candidate, "paths" | "uses">, path: SpecPath, use: string) => {
    const found = byKey.get(c.key);
    if (found) {
      found.paths.push(path);
      if (!found.uses.includes(use)) found.uses.push(use);
    } else byKey.set(c.key, { ...c, paths: [path], uses: [use] });
  };

  for (const [rulePath, use] of RULES) {
    walk(getIn(spec, rulePath) as Json, rulePath, (cmp, path) => {
      for (const side of ["left", "right"] as const) {
        const op = cmp[side];
        if (!isObject(op)) continue;
        if (op.type === "indicator" && isObject(op.params)) {
          const id = `${String(op.ind)}|${JSON.stringify(op.params)}|${String(op.source ?? "")}`;
          const name = describeOperand({ ...op, output: undefined, offset: undefined });
          for (const [p, v] of Object.entries(op.params)) {
            if (typeof v !== "number") continue;
            add(
              {
                key: `ind:${id}:${p}`,
                label: `${name} ${p.replace("_", " ")}`,
                group: "Indicators",
                value: v,
                integer: INTEGER_PARAMS.has(p) || Number.isInteger(v),
              },
              [...path, side, "params", p],
              use,
            );
          }
        } else if (op.type === "constant" && typeof op.value === "number") {
          const other = cmp[side === "left" ? "right" : "left"];
          add(
            {
              key: `const:${JSON.stringify([...path, side])}`,
              label: `Number compared with ${describeOperand(other)}`,
              group: "Numbers in rules",
              value: op.value,
              integer: false,
            },
            [...path, side, "value"],
            use,
          );
        }
      }
    });
  }

  const exits: [string, string][] = [
    ["stop_loss", "Stop loss"],
    ["target", "Target"],
    ["trailing_stop", "Trailing stop"],
  ];
  for (const [field, name] of exits) {
    const d = getIn(spec, ["exit", field]);
    if (!isObject(d)) continue;
    for (const [k, v] of Object.entries(d)) {
      if (k === "type" || typeof v !== "number") continue;
      add(
        {
          key: `exit:${field}:${k}`,
          label: `${name} ${k.replace("_", " ")}`,
          group: "Exits",
          value: v,
          integer: k === "period",
        },
        ["exit", field, k],
        "exits",
      );
    }
  }
  const bars = getIn(spec, ["exit", "time_exit", "bars"]);
  if (typeof bars === "number") {
    add(
      {
        key: "exit:time_exit",
        label: "Time exit bars",
        group: "Exits",
        value: bars,
        integer: true,
      },
      ["exit", "time_exit", "bars"],
      "exits",
    );
  }
  return [...byKey.values()];
}

/** A starting range around the current value: about ±50% in ~5 steps. */
export function defaultRange(c: Candidate): { start: number; stop: number; step: number } {
  const v = c.value;
  if (c.integer) {
    const step = Math.max(1, Math.round(Math.abs(v) / 5));
    const start = Math.max(1, v - 2 * step);
    return { start, stop: start + 4 * step, step };
  }
  const span = Math.abs(v) || 1;
  const step = Number((span / 4).toPrecision(2));
  const start = Number((v - 2 * step).toPrecision(6));
  return { start, stop: Number((start + 4 * step).toPrecision(6)), step };
}

/** How many values start..stop by step gives (0 when invalid). */
export function countValues(start: number, stop: number, step: number): number {
  if (!(step > 0) || stop < start || !Number.isFinite(start) || !Number.isFinite(stop)) return 0;
  return Math.floor((stop - start) / step + 1e-9) + 1;
}

/** The values of a range, as the server computes them. */
export function rangeValues(start: number, stop: number, step: number): number[] {
  const integral = [start, stop, step].every(Number.isInteger);
  return Array.from({ length: countValues(start, stop, step) }, (_, i) => {
    const v = start + i * step;
    return integral ? Math.round(v) : Number(v.toFixed(10));
  });
}
