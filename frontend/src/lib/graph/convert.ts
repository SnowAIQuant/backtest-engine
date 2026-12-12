/**
 * specToGraph / graphToSpec: pure conversions between the strategy spec JSON and the node
 * graph. graphToSpec(specToGraph(spec)).spec reproduces `spec` exactly (same JSON text).
 */
import { layoutGraph } from "@/lib/graph/layout";
import {
  type Graph,
  type GraphEdge,
  type GraphNode,
  handleIndex,
  type NodeKind,
  OUT,
} from "@/lib/graph/types";
import { isObject, type Json, type JsonObject, type Path } from "@/lib/spec/path";

const SINKS: { kind: NodeKind; parent: "entry" | "exit"; key: "long" | "short"; handle: string }[] =
  [
    { kind: "entryLong", parent: "entry", key: "long", handle: "in" },
    { kind: "entryShort", parent: "entry", key: "short", handle: "in" },
    { kind: "exit", parent: "exit", key: "long", handle: "long" },
    { kind: "exit", parent: "exit", key: "short", handle: "short" },
  ];

const clone = <T>(v: T): T => structuredClone(v);

/** `obj` with the given keys set to null (keeps their position), when present. */
function hollow(obj: JsonObject, keys: string[]): JsonObject {
  const out: JsonObject = {};
  for (const [k, v] of Object.entries(obj)) out[k] = keys.includes(k) ? null : clone(v);
  return out;
}

// ------------------------------------------------------------------ spec -> graph

export function specToGraph(spec: JsonObject): Graph {
  const nodes: GraphNode[] = [];
  const edges: GraphEdge[] = [];
  let n = 0;
  const add = (type: NodeKind, value: Json, extra: Partial<GraphNode> = {}) => {
    const id = `n${++n}`;
    nodes.push({ id, type, position: { x: 0, y: 0 }, data: { value }, ...extra });
    return id;
  };
  const link = (source: string, target: string, targetHandle: string) =>
    edges.push({ id: `e${edges.length + 1}`, source, target, sourceHandle: OUT, targetHandle });

  function operand(o: Json): string {
    if (isObject(o) && (o.type === "price" || o.type === "indicator" || o.type === "constant")) {
      return add(o.type, clone(o));
    }
    return add("raw", clone(o));
  }

  function condition(c: Json): string {
    if (!isObject(c)) return add("raw", clone(c));
    if (c.type === "compare") {
      const id = add("compare", hollow(c, ["left", "right"]));
      if ("left" in c) link(operand(c.left), id, "left");
      if ("right" in c) link(operand(c.right), id, "right");
      return id;
    }
    if ((c.type === "all" || c.type === "any") && Array.isArray(c.conditions)) {
      const id = add("logic", hollow(c, ["conditions"]));
      c.conditions.forEach((child, i) => link(condition(child), id, `in-${i}`));
      return id;
    }
    if (c.type === "not") {
      const id = add("logic", hollow(c, ["condition"]));
      if ("condition" in c) link(condition(c.condition), id, "in-0");
      return id;
    }
    return add("raw", clone(c));
  }

  // The settings node holds everything that isn't a condition tree.
  const skeleton = clone(spec);
  for (const { parent, key } of SINKS) {
    const p = skeleton[parent];
    if (isObject(p) && key in p) p[key] = null;
  }
  add("settings", skeleton, { deletable: false });
  const sinkIds: Record<string, string> = {};
  for (const kind of ["entryLong", "entryShort", "exit"] as const) {
    sinkIds[kind] = add(kind, null, { deletable: false });
  }
  for (const { kind, parent, key, handle } of SINKS) {
    const p = spec[parent];
    if (isObject(p) && key in p) link(condition(p[key]), sinkIds[kind], handle);
  }
  return layoutGraph({ nodes, edges });
}

// ------------------------------------------------------------------ graph -> spec

export type GraphProblem = { nodeId: string; message: string };

export type GraphToSpec = {
  spec: JsonObject;
  /** Where each node's output landed in the spec (a node used twice has two paths). */
  owners: { path: Path; nodeId: string }[];
  /** Structural problems (missing inputs, loops, …); the spec is produced anyway. */
  problems: GraphProblem[];
};

/**
 * Copies `value`, replacing its slot keys with built children (in place, so key order is
 * kept). A slot whose child is missing is left out; a connected slot the value lacks is
 * appended.
 */
function fill(value: JsonObject, slots: Record<string, () => Json | undefined>): JsonObject {
  const out: JsonObject = {};
  for (const [k, v] of Object.entries(value)) {
    if (k in slots) {
      const built = slots[k]();
      if (built !== undefined) out[k] = built;
    } else {
      out[k] = clone(v);
    }
  }
  for (const k of Object.keys(slots)) {
    if (!(k in value)) {
      const built = slots[k]();
      if (built !== undefined) out[k] = built;
    }
  }
  return out;
}

export function graphToSpec(graph: Graph): GraphToSpec {
  const byId = new Map(graph.nodes.map((n) => [n.id, n]));
  const inputs = new Map<string, GraphEdge[]>();
  for (const e of graph.edges) {
    if (!byId.has(e.source) || !byId.has(e.target)) continue;
    inputs.set(e.target, [...(inputs.get(e.target) ?? []), e]);
  }
  const owners: GraphToSpec["owners"] = [];
  const problems: GraphProblem[] = [];
  const problem = (nodeId: string, message: string) => {
    if (!problems.some((p) => p.nodeId === nodeId && p.message === message)) {
      problems.push({ nodeId, message });
    }
  };
  const sourceOf = (nodeId: string, handle: string) =>
    (inputs.get(nodeId) ?? []).find((e) => e.targetHandle === handle)?.source;

  function build(nodeId: string, path: Path, stack: string[]): Json | undefined {
    const node = byId.get(nodeId);
    if (!node) return undefined;
    if (stack.includes(nodeId)) {
      problem(nodeId, "This node feeds into itself (a loop); the loop is left out.");
      return undefined;
    }
    owners.push({ path, nodeId });
    const inner = [...stack, nodeId];
    const value = node.data.value;
    const child = (handle: string, key: string | number, required: string | null) => () => {
      const src = sourceOf(nodeId, handle);
      if (src === undefined) {
        if (required) problem(nodeId, required);
        return undefined;
      }
      return build(src, [...path, key], inner);
    };

    switch (node.type) {
      case "compare": {
        const v = isObject(value) ? value : { type: "compare" };
        return fill(v, {
          left: child("left", "left", "Connect a value to the left input."),
          right: child("right", "right", "Connect a value to the right input."),
        });
      }
      case "logic": {
        const v = isObject(value) ? value : { type: "all", conditions: null };
        const edges = (inputs.get(nodeId) ?? [])
          .filter((e) => handleIndex(e.targetHandle) >= 0)
          .sort((a, b) => handleIndex(a.targetHandle) - handleIndex(b.targetHandle));
        if (v.type === "not") {
          if (edges.length > 1) problem(nodeId, "NOT takes one input; only the first is used.");
          const first = edges[0]?.targetHandle ?? "in-0";
          return fill(v, { condition: child(first, "condition", "Connect a condition to NOT.") });
        }
        if (edges.length === 0) problem(nodeId, "Connect at least one condition.");
        return fill(v, {
          conditions: () =>
            edges
              .map((e, i) => build(e.source, [...path, "conditions", i], inner))
              .filter((c): c is Json => c !== undefined),
        });
      }
      default:
        // operands and raw nodes are leaves
        return clone(value);
    }
  }

  const settings = graph.nodes.find((n) => n.type === "settings");
  const skeleton = settings && isObject(settings.data.value) ? settings.data.value : {};
  if (settings) owners.push({ path: [], nodeId: settings.id });

  const sinkSlots = (parent: "entry" | "exit") => {
    const slots: Record<string, () => Json | undefined> = {};
    for (const s of SINKS.filter((s) => s.parent === parent)) {
      const sink = graph.nodes.find((n) => n.type === s.kind);
      if (!sink) continue;
      slots[s.key] = () => {
        const src = sourceOf(sink.id, s.handle);
        if (src === undefined) return undefined;
        owners.push({ path: [parent, s.key], nodeId: sink.id });
        return build(src, [parent, s.key], [sink.id]);
      };
    }
    return slots;
  };

  const top: Record<string, () => Json | undefined> = {};
  for (const parent of ["entry", "exit"] as const) {
    const base = skeleton[parent];
    const slots = sinkSlots(parent);
    top[parent] = () => {
      if (base !== undefined && !isObject(base)) return clone(base); // not an object: as is
      const filled = fill(isObject(base) ? base : {}, slots);
      return base === undefined && Object.keys(filled).length === 0 ? undefined : filled;
    };
  }
  const spec = fill(skeleton, top);

  // nodes that feed nothing in the strategy
  const used = new Set(owners.map((o) => o.nodeId));
  for (const node of graph.nodes) {
    if (
      !used.has(node.id) &&
      !["settings", "entryLong", "entryShort", "exit"].includes(node.type)
    ) {
      problem(node.id, "Not connected to an entry or exit, so it isn't part of the strategy.");
    }
  }
  return { spec, owners, problems };
}

/** The node (and the rest of the path inside it) that a spec path belongs to. */
export function ownerOf(
  owners: GraphToSpec["owners"],
  path: Path,
): { nodeId: string; rest: Path } | null {
  let best: { nodeId: string; rest: Path; len: number } | null = null;
  for (const o of owners) {
    if (o.path.length <= path.length && o.path.every((k, i) => path[i] === k)) {
      if (!best || o.path.length >= best.len) {
        // ties: the later owner is the deeper node (a sink records its path before its input)
        best = { nodeId: o.nodeId, rest: path.slice(o.path.length), len: o.path.length };
      }
    }
  }
  return best && { nodeId: best.nodeId, rest: best.rest };
}
