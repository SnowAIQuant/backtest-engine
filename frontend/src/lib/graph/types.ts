/**
 * The visual editor's graph. It is plain data (compatible with React Flow's Node / Edge), and
 * the conversions in convert.ts are pure functions of it.
 *
 * Each node keeps the spec fragment it stands for in `data.value`, with its child slots
 * (compare.left/right, all/any.conditions, not.condition, …) set to null. Children come from
 * edges. Keeping the fragment as-is is what makes spec → graph → spec reproduce the JSON
 * exactly, key order included.
 */
import type { Json, JsonObject } from "@/lib/spec/path";

export type NodeKind =
  | "price"
  | "indicator"
  | "constant"
  | "compare"
  | "logic"
  | "entryLong"
  | "entryShort"
  | "exit"
  | "settings"
  | "raw";

export type GraphNodeData = { value: Json };

export type GraphNode = {
  id: string;
  type: NodeKind;
  position: { x: number; y: number };
  data: GraphNodeData;
  deletable?: boolean;
  selected?: boolean;
  measured?: { width?: number; height?: number };
};

export type GraphEdge = {
  id: string;
  source: string;
  target: string;
  sourceHandle?: string | null;
  targetHandle?: string | null;
  selected?: boolean;
};

export type Graph = { nodes: GraphNode[]; edges: GraphEdge[] };

/** What flows along an edge: a number (operands) or true/false (conditions). */
export type PortType = "value" | "condition" | "any";

export const OUT = "out";

/** The nodes there is always exactly one of; they can't be deleted or added. */
export const FIXED_KINDS: NodeKind[] = ["entryLong", "entryShort", "exit", "settings"];

export const isOperandKind = (k: NodeKind) =>
  k === "price" || k === "indicator" || k === "constant";

export function outputType(kind: NodeKind): PortType | null {
  if (isOperandKind(kind)) return "value";
  if (kind === "compare" || kind === "logic") return "condition";
  if (kind === "raw") return "any";
  return null; // sinks and settings have no output
}

/** Input handles of a node and what they accept. Logic nodes have in-0 … in-n. */
export function inputType(node: GraphNode, handle: string): PortType | null {
  switch (node.type) {
    case "compare":
      return handle === "left" || handle === "right" ? "value" : null;
    case "logic":
      return /^in-\d+$/.test(handle) ? "condition" : null;
    case "entryLong":
    case "entryShort":
      return handle === "in" ? "condition" : null;
    case "exit":
      return handle === "long" || handle === "short" ? "condition" : null;
    default:
      return null;
  }
}

export const logicType = (node: GraphNode): "all" | "any" | "not" | null => {
  const v = node.data.value as JsonObject | null;
  const t = v && typeof v === "object" && !Array.isArray(v) ? v.type : null;
  return t === "all" || t === "any" || t === "not" ? t : null;
};

export const handleIndex = (h: string | null | undefined) =>
  h && h.startsWith("in-") ? Number(h.slice(3)) : -1;
