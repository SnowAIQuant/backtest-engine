"use client";

import "@xyflow/react/dist/style.css";

import {
  Background,
  Controls,
  type EdgeChangeset,
  MiniMap,
  type NodeChangeset,
  Panel,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
} from "@xyflow/react";
import { LayoutGrid, Plus, Redo2, Undo2 } from "lucide-react";
import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";

import { type NodeProblem, VisualContext } from "@/components/visual/context";
import { NODE_TYPES } from "@/components/visual/nodes";
import { Button } from "@/components/ui/button";
import type { Problem } from "@/lib/api/client";
import { compactLogicInputs, connect, connectionError, newNodeValue } from "@/lib/graph/connect";
import { graphToSpec, ownerOf, specToGraph } from "@/lib/graph/convert";
import { type History, initHistory, push, redo, replace, undo } from "@/lib/graph/history";
import { layoutGraph } from "@/lib/graph/layout";
import type { Graph, GraphEdge, GraphNode, NodeKind } from "@/lib/graph/types";
import { jsonEqual } from "@/lib/spec/equal";
import type { Indicator } from "@/lib/spec/model";
import type { Json, JsonObject } from "@/lib/spec/path";

/** What the visual tab remembers while another tab is open: its graph and undo history. */
export type VisualCache = { spec: JsonObject; history: History<Graph> };

const ADD: { label: string; kind: Parameters<typeof newNodeValue>[0] }[] = [
  { label: "Price", kind: "price" },
  { label: "Indicator", kind: "indicator" },
  { label: "Number", kind: "constant" },
  { label: "Compare", kind: "compare" },
  { label: "AND", kind: "all" },
  { label: "OR", kind: "any" },
  { label: "NOT", kind: "not" },
];

const kindOf = (value: Json, fallback: NodeKind): NodeKind => {
  const t = value && typeof value === "object" && !Array.isArray(value) ? value.type : null;
  if (t === "price" || t === "indicator" || t === "constant") return t;
  return fallback;
};

type Props = {
  spec: JsonObject;
  onChange: (spec: JsonObject) => void;
  indicators: Indicator[];
  problems: Problem[];
  cache: VisualCache | null;
  onCache: (cache: VisualCache) => void;
};

function Editor({ spec, onChange, indicators, problems, cache, onCache }: Props) {
  const flow = useReactFlow();
  const idPrefix = "v" + useId().replace(/[^A-Za-z0-9_-]/g, "");
  const wrapper = useRef<HTMLDivElement>(null);
  // Reuse the graph (positions, unconnected nodes, undo history) if the spec is still the one
  // this editor produced; otherwise rebuild it from the spec.
  const [history, setHistoryState] = useState<History<Graph>>(() =>
    cache && cache.spec === spec ? cache.history : initHistory(specToGraph(spec)),
  );
  const historyRef = useRef(history);
  const specRef = useRef(spec);
  const dragStart = useRef<Graph | null>(null);
  // a graph built from the spec is laid out again once React Flow has measured the nodes
  const needsLayout = useRef(!(cache && cache.spec === spec));
  const [connectError, setConnectError] = useState<string | null>(null);
  const graph = history.present;

  /** Record a new history state; emit the spec when it changed. */
  const commit = useCallback(
    (next: History<Graph>, recordable = true) => {
      historyRef.current = next;
      setHistoryState(next);
      if (!recordable) return;
      const produced = graphToSpec(next.present).spec;
      const spec = jsonEqual(produced, specRef.current) ? specRef.current : produced;
      if (spec !== specRef.current) {
        specRef.current = spec;
        onChange(spec);
      }
      onCache({ spec, history: next });
    },
    [onChange, onCache],
  );
  const apply = useCallback(
    (next: Graph, tag: string | null = null) => commit(push(historyRef.current, next, tag)),
    [commit],
  );

  const setValue = useCallback(
    (nodeId: string, value: Json, tag?: string) => {
      const g = historyRef.current.present;
      apply(
        {
          edges: g.edges,
          nodes: g.nodes.map((n) =>
            n.id === nodeId ? { ...n, type: kindOf(value, n.type), data: { value } } : n,
          ),
        },
        tag ? `${nodeId}:${tag}` : null,
      );
    },
    [apply],
  );

  const onNodesChange = useCallback(
    (changes: NodeChangeset<GraphNode>) => {
      const h = historyRef.current;
      const nodes = changes.applyTo(h.present.nodes);
      const removed = changes.getByType("remove").map((c) => c.id);
      if (removed.length) {
        const edges = h.present.edges.filter(
          (e) => !removed.includes(e.source) && !removed.includes(e.target),
        );
        apply(compactLogicInputs({ nodes, edges }));
      } else {
        let next: Graph = { nodes, edges: h.present.edges };
        if (needsLayout.current && nodes.every((n) => n.measured?.width && n.measured.height)) {
          needsLayout.current = false;
          next = layoutGraph(next); // with real sizes, so nothing overlaps
          requestAnimationFrame(() => void flow.fitView({ padding: 0.08 }));
        }
        commit(replace(h, next), false); // moves, sizes, selection: no undo step
      }
    },
    [apply, commit, flow],
  );

  const onEdgesChange = useCallback(
    (changes: EdgeChangeset<GraphEdge>) => {
      const h = historyRef.current;
      const edges = changes.applyTo(h.present.edges);
      if (changes.getByType("remove").length)
        apply(compactLogicInputs({ nodes: h.present.nodes, edges }));
      else commit(replace(h, { nodes: h.present.nodes, edges }), false);
    },
    [apply, commit],
  );

  const onConnect = useCallback(
    (c: {
      source: string;
      target: string;
      sourceHandle?: string | null;
      targetHandle?: string | null;
    }) => {
      const g = historyRef.current.present;
      const error = connectionError(g, c);
      setConnectError(error);
      if (!error) apply(connect(g, c));
    },
    [apply],
  );

  const addNode = (kind: Parameters<typeof newNodeValue>[0]) => {
    const g = historyRef.current.present;
    const box = wrapper.current?.getBoundingClientRect();
    const center = box
      ? flow.screenToFlowPosition({ x: box.left + box.width / 2, y: box.top + box.height / 3 })
      : { x: 0, y: 0 };
    const value = newNodeValue(kind);
    const type: NodeKind =
      kind === "all" || kind === "any" || kind === "not" ? "logic" : kindOf(value, "compare");
    let n = g.nodes.length + 1;
    while (g.nodes.some((x) => x.id === `n${n}`)) n++;
    const node: GraphNode = {
      id: `n${n}`,
      type,
      position: { x: center.x + (n % 5) * 12, y: center.y + (n % 5) * 12 },
      data: { value },
      selected: true,
    };
    apply({ edges: g.edges, nodes: [...g.nodes.map((x) => ({ ...x, selected: false })), node] });
  };

  const autoLayout = () => {
    apply(layoutGraph(historyRef.current.present));
    requestAnimationFrame(() => void flow.fitView({ padding: 0.1, duration: 300 }));
  };
  const doUndo = useCallback(() => commit(undo(historyRef.current)), [commit]);
  const doRedo = useCallback(() => commit(redo(historyRef.current)), [commit]);

  // Ctrl/Cmd+Z, Ctrl/Cmd+Shift+Z and Ctrl/Cmd+Y while the editor is shown (form fields keep
  // their own text undo).
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (target?.closest?.("input, textarea, select, [contenteditable=true]")) return;
      if (!wrapper.current?.offsetParent) return; // hidden (another tab, or a kept-alive page)
      const mod = e.metaKey || e.ctrlKey;
      const key = e.key.toLowerCase();
      if (mod && key === "z") {
        e.preventDefault();
        if (e.shiftKey) doRedo();
        else doUndo();
      } else if (mod && key === "y") {
        e.preventDefault();
        doRedo();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [doUndo, doRedo]);

  // problems, per node
  const derived = useMemo(() => graphToSpec(graph), [graph]);
  const serverProblems = useMemo(() => {
    const map = new Map<string, NodeProblem[]>();
    for (const p of problems) {
      const owner = ownerOf(derived.owners, p.path);
      if (!owner) continue;
      map.set(owner.nodeId, [
        ...(map.get(owner.nodeId) ?? []),
        { rest: owner.rest, message: p.message, location: p.location },
      ]);
    }
    return map;
  }, [problems, derived]);
  const graphProblems = useMemo(() => {
    const map = new Map<string, string[]>();
    for (const p of derived.problems) map.set(p.nodeId, [...(map.get(p.nodeId) ?? []), p.message]);
    return map;
  }, [derived]);
  const loose = derived.problems.filter((p) => p.message.startsWith("Not connected")).length;

  const ctx = useMemo(
    () => ({ graph, indicators, idPrefix, setValue, serverProblems, graphProblems }),
    [graph, indicators, idPrefix, setValue, serverProblems, graphProblems],
  );

  return (
    <VisualContext value={ctx}>
      <div className="flex flex-col gap-2">
        <div role="toolbar" aria-label="Graph tools" className="flex flex-wrap items-center gap-1">
          {ADD.map((a) => (
            <Button
              key={a.kind}
              size="xs"
              variant="outline"

              onClick={() => addNode(a.kind)}
            >
              <Plus aria-hidden /> {a.label}
            </Button>
          ))}
          <span className="bg-border mx-1 w-px self-stretch" />
          <Button
            size="xs"
            variant="outline"

            aria-label="Undo"
            title="Undo (Ctrl+Z)"
            disabled={!history.past.length}
            onClick={doUndo}
          >
            <Undo2 aria-hidden />
          </Button>
          <Button
            size="xs"
            variant="outline"

            aria-label="Redo"
            title="Redo (Ctrl+Shift+Z)"
            disabled={!history.future.length}
            onClick={doRedo}
          >
            <Redo2 aria-hidden />
          </Button>
          <Button size="xs" variant="outline" onClick={autoLayout}>
            <LayoutGrid aria-hidden /> Tidy
          </Button>
        </div>
        <div
          ref={wrapper}
          className="bg-background h-[72vh] min-h-[560px] overflow-hidden rounded-xl border"
        >
          <ReactFlow<GraphNode, GraphEdge>
            nodes={graph.nodes}
            edges={graph.edges}
            nodeTypes={NODE_TYPES}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onConnect={onConnect}
            onNodeDragStart={() => {
              dragStart.current = historyRef.current.present;
            }}
            onNodeDragStop={() => {
              const before = dragStart.current;
              dragStart.current = null;
              const h = historyRef.current;
              if (before && before !== h.present) {
                commit({ ...h, past: [...h.past, before], future: [], tag: null, at: 0 });
              }
            }}
            deleteKeyCode={["Backspace", "Delete"]}
            fitView
            fitViewOptions={{ padding: 0.1 }}
            minZoom={0.15}
            proOptions={{ hideAttribution: true }}
          >
            <Background gap={20} />
            <Controls aria-label="Zoom controls" />
            <MiniMap pannable zoomable aria-label="Mini map" className="!bg-card" />
            {(connectError || loose > 0) && (
              <Panel position="top-center" className="flex flex-col items-center gap-1">
                {connectError && (
                  <p
                    role="alert"
                    className="bg-destructive/10 text-destructive border-destructive/30 rounded-md border px-3 py-1.5 text-xs"
                  >
                    Can’t connect: {connectError}{" "}
                    <button
                      type="button"
                      className="underline"
                      onClick={() => setConnectError(null)}
                    >
                      Dismiss
                    </button>
                  </p>
                )}
                {loose > 0 && (
                  <p className="bg-card text-muted-foreground rounded-md border px-3 py-1 text-xs">
                    {loose} unconnected node{loose === 1 ? "" : "s"}: not part of the strategy, and
                    dropped if you edit in another tab.
                  </p>
                )}
              </Panel>
            )}
          </ReactFlow>
        </div>
      </div>
    </VisualContext>
  );
}

/** The strategy as a node graph (React Flow). Edits go back to the spec through graphToSpec. */
export function VisualEditor(props: Props) {
  return (
    <ReactFlowProvider>
      <Editor {...props} />
    </ReactFlowProvider>
  );
}
