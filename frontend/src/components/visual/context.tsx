"use client";

import { createContext, useContext } from "react";

import type { Graph } from "@/lib/graph/types";
import type { Indicator } from "@/lib/spec/model";
import type { Json, Path } from "@/lib/spec/path";

/** A server problem placed on a node: `rest` is its path inside the node's value. */
export type NodeProblem = { rest: Path; message: string; location: string };

export type Visual = {
  graph: Graph;
  indicators: Indicator[];
  idPrefix: string;
  /** Replace a node's value. Edits with the same `tag` in quick succession are one undo step. */
  setValue: (nodeId: string, value: Json, tag?: string) => void;
  serverProblems: Map<string, NodeProblem[]>;
  graphProblems: Map<string, string[]>;
};

export const VisualContext = createContext<Visual | null>(null);

export function useVisual(): Visual {
  const v = useContext(VisualContext);
  if (!v) throw new Error("useVisual outside <VisualContext>");
  return v;
}
