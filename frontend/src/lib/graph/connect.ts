/** Connection rules and graph edits for the visual editor (pure). */
import {
  type Graph,
  type GraphEdge,
  type GraphNode,
  handleIndex,
  inputType,
  logicType,
  type NodeKind,
  OUT,
  outputType,
} from "@/lib/graph/types";
import type { Json, JsonObject } from "@/lib/spec/path";

export type Connection = {
  source: string;
  target: string;
  sourceHandle?: string | null;
  targetHandle?: string | null;
};

const KIND_NAME: Record<NodeKind, string> = {
  price: "Price",
  indicator: "Indicator",
  constant: "Number",
  compare: "Compare",
  logic: "Logic",
  entryLong: "Entry long",
  entryShort: "Entry short",
  exit: "Exit",
  settings: "Settings",
  raw: "JSON",
};

/** Whether `target` can reach `source` already (so source → target would close a loop). */
function reaches(graph: Graph, from: string, to: string): boolean {
  const seen = new Set<string>();
  const stack = [from];
  while (stack.length) {
    const id = stack.pop()!;
    if (id === to) return true;
    if (seen.has(id)) continue;
    seen.add(id);
    for (const e of graph.edges) if (e.source === id) stack.push(e.target);
  }
  return false;
}

/** null when the connection is allowed, otherwise why not (shown to the user). */
export function connectionError(graph: Graph, c: Connection): string | null {
  const source = graph.nodes.find((n) => n.id === c.source);
  const target = graph.nodes.find((n) => n.id === c.target);
  if (!source || !target) return "Unknown node.";
  if (source.id === target.id) return "A node can't connect to itself.";
  const out = outputType(source.type);
  if (!out) return `${KIND_NAME[source.type]} has no output.`;
  const accepts = inputType(target, c.targetHandle ?? "");
  if (!accepts) return `${KIND_NAME[target.type]} has no input there.`;
  if (out !== "any" && out !== accepts) {
    return accepts === "value"
      ? `${KIND_NAME[target.type]} compares values (price, indicator or number); ${KIND_NAME[source.type]} gives true/false.`
      : `${KIND_NAME[target.type]} needs a condition (Compare or Logic); ${KIND_NAME[source.type]} gives a number.`;
  }
  if (target.type === "logic" && logicType(target) === "not") {
    const others = graph.edges.filter(
      (e) => e.target === target.id && e.targetHandle !== c.targetHandle,
    );
    if (others.length) return "NOT takes a single condition.";
  }
  if (reaches(graph, target.id, source.id)) return "That would make a loop.";
  return null;
}

/**
 * Adds the edge, replacing whatever was already plugged into that input (every input takes
 * one edge; logic nodes grow a new free input instead).
 */
export function connect(graph: Graph, c: Connection): Graph {
  const handle = c.targetHandle ?? "";
  const edges = graph.edges.filter((e) => !(e.target === c.target && e.targetHandle === handle));
  const edge: GraphEdge = {
    id: `e-${c.source}-${c.target}-${handle}-${Date.now().toString(36)}`,
    source: c.source,
    target: c.target,
    sourceHandle: OUT,
    targetHandle: handle,
  };
  return compactLogicInputs({ nodes: graph.nodes, edges: [...edges, edge] });
}

/** Renumbers each logic node's inputs to in-0 … in-(n-1), keeping their order. */
export function compactLogicInputs(graph: Graph): Graph {
  const logic = new Set(graph.nodes.filter((n) => n.type === "logic").map((n) => n.id));
  const groups = new Map<string, GraphEdge[]>();
  for (const e of graph.edges) {
    if (logic.has(e.target)) groups.set(e.target, [...(groups.get(e.target) ?? []), e]);
  }
  const renamed = new Map<GraphEdge, string>();
  for (const list of groups.values()) {
    [...list]
      .sort((a, b) => handleIndex(a.targetHandle) - handleIndex(b.targetHandle))
      .forEach((e, i) => {
        if (e.targetHandle !== `in-${i}`) renamed.set(e, `in-${i}`);
      });
  }
  if (!renamed.size) return graph;
  return {
    nodes: graph.nodes,
    edges: graph.edges.map((e) => (renamed.has(e) ? { ...e, targetHandle: renamed.get(e)! } : e)),
  };
}

/** Number of input handles to draw on a logic node: the connected ones plus one free. */
export function logicHandleCount(graph: Graph, node: GraphNode): number {
  if (logicType(node) === "not") return 1;
  const used = graph.edges
    .filter((e) => e.target === node.id)
    .map((e) => handleIndex(e.targetHandle));
  return Math.max(-1, ...used) + 2;
}

/** A logic node's value after switching between AND / OR / NOT (other keys are kept). */
export function switchLogic(value: Json, to: "all" | "any" | "not"): JsonObject {
  const base: JsonObject =
    value && typeof value === "object" && !Array.isArray(value) ? { ...value } : {};
  const from = base.type;
  base.type = to;
  if (to === "not" && from !== "not") {
    delete base.conditions;
    base.condition = null;
  } else if (to !== "not" && from === "not") {
    delete base.condition;
    base.conditions = null;
  }
  return base;
}

export function newNodeValue(
  kind: "price" | "indicator" | "constant" | "compare" | "all" | "any" | "not",
): Json {
  switch (kind) {
    case "price":
      return { type: "price", field: "close" };
    case "indicator":
      return { type: "indicator", ind: "SMA", params: { period: 20 }, source: "close" };
    case "constant":
      return { type: "constant", value: 0 };
    case "compare":
      return { type: "compare", left: null, op: "gt", right: null };
    case "not":
      return { type: "not", condition: null };
    default:
      return { type: kind, conditions: null };
  }
}
