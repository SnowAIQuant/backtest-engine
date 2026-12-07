"use client";

import { createContext, useContext } from "react";

import type { Problem } from "@/lib/api/client";
import type { Indicator } from "@/lib/spec/model";
import { getIn, type JsonObject, type Path, pathKey } from "@/lib/spec/path";

export type Builder = {
  spec: JsonObject;
  /** Write `value` at `path` (undefined deletes it). Nothing else in the spec changes. */
  update: (path: Path, value: unknown) => void;
  /** Apply a whole-document change (used for moves, inserts and wraps). */
  edit: (fn: (spec: JsonObject) => JsonObject) => void;
  indicators: Indicator[];
  /** Server problems by exact path. */
  problems: Map<string, Problem[]>;
  /** Unique per builder, so ids stay unique when Next keeps a hidden copy of a page mounted. */
  idPrefix: string;
};

export const BuilderContext = createContext<Builder | null>(null);

export function useBuilder(): Builder {
  const b = useContext(BuilderContext);
  if (!b) throw new Error("useBuilder outside <BuilderContext>");
  return b;
}

/** The value at `path`, and a setter for it. */
export function useAt<T = unknown>(path: Path): [T | undefined, (v: unknown) => void] {
  const b = useBuilder();
  return [getIn(b.spec, path) as T | undefined, (v) => b.update(path, v)];
}

export function useProblems(path: Path): Problem[] {
  return useBuilder().problems.get(pathKey(path)) ?? [];
}

/** A DOM id for the control editing `path` (used by labels and "jump to problem"). */
export const fieldId = (prefix: string, path: Path) =>
  `${prefix}-` + (path.length ? path.join("-") : "spec").replace(/[^A-Za-z0-9_-]/g, "_");

/** The id for `path` in the current builder. */
export function useFieldId(path: Path): string {
  return fieldId(useBuilder().idPrefix, path);
}

export function groupProblems(problems: Problem[]): Map<string, Problem[]> {
  const map = new Map<string, Problem[]>();
  for (const p of problems) {
    const key = pathKey(p.path);
    map.set(key, [...(map.get(key) ?? []), p]);
  }
  return map;
}
