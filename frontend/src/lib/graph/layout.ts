/** Left-to-right auto-layout with dagre: operands → comparisons → logic → entry / exit. */
import dagre from "@dagrejs/dagre";

import type { Graph, GraphNode, NodeKind } from "@/lib/graph/types";
import { isObject } from "@/lib/spec/path";

/** Approximate rendered sizes, so the layout leaves room (measured sizes win when known). */
export function nodeSize(node: GraphNode): { width: number; height: number } {
  const measured = node.measured;
  if (measured?.width && measured.height) return { width: measured.width, height: measured.height };
  const v = node.data.value;
  const sizes: Record<NodeKind, [number, number]> = {
    price: [240, 150],
    indicator: [260, 200],
    constant: [200, 110],
    compare: [200, 120],
    logic: [170, 120],
    entryLong: [170, 80],
    entryShort: [170, 80],
    exit: [170, 110],
    settings: [340, 640],
    raw: [240, 140],
  };
  const [width, base] = sizes[node.type];
  let height = base;
  if (node.type === "indicator" && isObject(v) && isObject(v.params)) {
    height += 36 * Math.max(0, Object.keys(v.params).length - 1);
  }
  return { width, height };
}

export function layoutGraph(graph: Graph): Graph {
  const g = new dagre.graphlib.Graph();
  g.setGraph({ rankdir: "LR", nodesep: 24, ranksep: 70, marginx: 20, marginy: 20 });
  g.setDefaultEdgeLabel(() => ({}));
  const flow = graph.nodes.filter((n) => n.type !== "settings");
  for (const n of flow) g.setNode(n.id, nodeSize(n));
  for (const e of graph.edges) {
    if (g.hasNode(e.source) && g.hasNode(e.target)) g.setEdge(e.source, e.target);
  }
  dagre.layout(g);

  let right = 0;
  let top = Infinity;
  const nodes = graph.nodes.map((n) => {
    if (n.type === "settings") return n;
    const p = g.node(n.id);
    const { width, height } = nodeSize(n);
    const position = { x: Math.round(p.x - width / 2), y: Math.round(p.y - height / 2) };
    right = Math.max(right, position.x + width);
    top = Math.min(top, position.y);
    return { ...n, position };
  });
  // the settings node sits to the right of the flow
  return {
    edges: graph.edges,
    nodes: nodes.map((n) =>
      n.type === "settings"
        ? { ...n, position: { x: right + 80, y: Number.isFinite(top) ? top : 0 } }
        : n,
    ),
  };
}
