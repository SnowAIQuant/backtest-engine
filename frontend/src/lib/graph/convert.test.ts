import { describe, expect, it } from "vitest";

import { compactLogicInputs, connect, connectionError, switchLogic } from "@/lib/graph/connect";
import { graphToSpec, ownerOf, specToGraph } from "@/lib/graph/convert";
import { initHistory, push, redo, undo } from "@/lib/graph/history";
import type { Graph, GraphNode, NodeKind } from "@/lib/graph/types";
import { getIn, type JsonObject } from "@/lib/spec/path";
import { cloneSpec, TEMPLATES } from "@/lib/spec/templates";

const roundTrip = (spec: JsonObject) => graphToSpec(specToGraph(spec));
const spec = (id: string) => cloneSpec(TEMPLATES.find((t) => t.id === id)!.spec);
const kinds = (g: Graph) => g.nodes.map((n) => n.type).sort();
const nodeOf = (g: Graph, type: NodeKind) => g.nodes.find((n) => n.type === type)!;
const at = (g: Graph, nodeId: string, handle: string) =>
  g.edges.find((e) => e.target === nodeId && e.targetHandle === handle)?.source;

describe("round trip spec → graph → spec", () => {
  it.each(TEMPLATES.map((t) => [t.id]))("%s gives identical JSON", (id) => {
    const original = spec(id);
    const out = roundTrip(original);
    expect(JSON.stringify(out.spec)).toBe(JSON.stringify(original));
    expect(out.problems).toEqual([]);
  });

  it("does not mutate the input", () => {
    const original = spec("opening_range_breakout");
    const copy = JSON.stringify(original);
    roundTrip(original);
    expect(JSON.stringify(original)).toBe(copy);
  });

  it("keeps unusual key order, unknown nodes and odd shapes exactly", () => {
    const odd: JsonObject = {
      timeframe: "1d",
      exit: { stop_loss: { type: "pct", percent: 2 }, long: { type: "mystery", x: [1, 2] } },
      entry: {
        short: {
          op: "lt",
          right: { value: 3, type: "constant" },
          type: "compare",
          left: { field: "low", type: "price", offset: 2 },
        },
        long: {
          type: "any",
          conditions: [
            { type: "not", condition: { type: "all", conditions: [] } },
            { type: "compare", op: "gt", left: "oops" },
          ],
        },
      },
      extra: null,
    };
    const out = roundTrip(odd);
    expect(JSON.stringify(out.spec)).toBe(JSON.stringify(odd));
  });

  it("handles specs without entry or exit", () => {
    for (const s of [
      {},
      { entry: {} },
      { exit: "nonsense" },
      { entry: { long: 5 } },
    ] as JsonObject[]) {
      expect(JSON.stringify(roundTrip(s).spec)).toBe(JSON.stringify(s));
    }
  });
});

describe("spec → graph", () => {
  it("makes one node per operand, comparison and group, plus the fixed nodes", () => {
    const g = specToGraph(spec("rsi_mean_reversion"));
    expect(kinds(g)).toEqual(
      [
        "compare",
        "compare",
        "compare",
        "compare",
        "constant",
        "constant",
        "entryLong",
        "entryShort",
        "exit",
        "indicator",
        "indicator",
        "indicator",
        "logic",
        "logic",
        "price",
        "price",
        "price",
        "settings",
      ].sort(),
    );
    const entry = nodeOf(g, "entryLong");
    const group = g.nodes.find((n) => n.id === at(g, entry.id, "in"))!;
    expect(group.data.value).toEqual({ type: "all", conditions: null });
    expect(at(g, group.id, "in-0")).toBeDefined();
    expect(at(g, group.id, "in-1")).toBeDefined();
    // the settings node holds everything else, with the rules hollowed out
    expect(getIn(nodeOf(g, "settings").data.value, ["entry"])).toEqual({ long: null });
    expect(getIn(nodeOf(g, "settings").data.value, ["exit", "time_exit"])).toEqual({
      type: "bars",
      bars: 10,
    });
    expect(nodeOf(g, "settings").deletable).toBe(false);
  });

  it("lays out left to right: operands, comparisons, groups, entry / exit, then settings", () => {
    const g = specToGraph(spec("rsi_mean_reversion"));
    const x = (t: NodeKind) => g.nodes.filter((n) => n.type === t).map((n) => n.position.x);
    expect(Math.max(...x("price"), ...x("indicator"), ...x("constant"))).toBeLessThan(
      Math.min(...x("compare")),
    );
    expect(Math.max(...x("compare"))).toBeLessThan(Math.min(...x("logic")));
    expect(Math.max(...x("logic"))).toBeLessThan(x("entryLong")[0]);
    expect(
      Math.max(...g.nodes.filter((n) => n.type !== "settings").map((n) => n.position.x)),
    ).toBeLessThan(x("settings")[0]);
    const spots = new Set(g.nodes.map((n) => `${n.position.x},${n.position.y}`));
    expect(spots.size).toBe(g.nodes.length); // no two nodes on the same spot
  });
});

describe("graph → spec after edits", () => {
  const base = () => specToGraph(spec("ema_crossover"));

  it("a value used twice (fan-out) is written into both places", () => {
    let g = base();
    const exitCompare = at(g, nodeOf(g, "exit").id, "long")!;
    const entryCompare = at(g, nodeOf(g, "entryLong").id, "in")!;
    const fast = at(g, entryCompare, "left")!;
    g = connect(g, { source: fast, target: exitCompare, targetHandle: "left" });
    const out = graphToSpec(g);
    expect(getIn(out.spec, ["exit", "long", "left"])).toEqual(
      getIn(out.spec, ["entry", "long", "left"]),
    );
    expect(out.owners.filter((o) => o.nodeId === fast).map((o) => o.path)).toEqual([
      ["entry", "long", "left"],
      ["exit", "long", "left"],
    ]);
    // the replaced EMA node is now unconnected, and reported
    expect(out.problems.map((p) => p.message)).toEqual([
      "Not connected to an entry or exit, so it isn't part of the strategy.",
    ]);
  });

  it("a missing input leaves the key out and flags the node", () => {
    let g = base();
    const cmp = at(g, nodeOf(g, "entryLong").id, "in")!;
    g = { ...g, edges: g.edges.filter((e) => !(e.target === cmp && e.targetHandle === "right")) };
    const out = graphToSpec(g);
    expect(Object.keys(getIn(out.spec, ["entry", "long"]) as object)).toEqual([
      "type",
      "left",
      "op",
    ]);
    expect(out.problems).toContainEqual({
      nodeId: cmp,
      message: "Connect a value to the right input.",
    });
  });

  it("disconnecting a sink removes the rule; connecting a new one adds it", () => {
    let g = base();
    const entryCmp = at(g, nodeOf(g, "entryLong").id, "in")!;
    g = connect(g, { source: entryCmp, target: nodeOf(g, "entryShort").id, targetHandle: "in" });
    expect(Object.keys(graphToSpec(g).spec.entry as object)).toEqual(["long", "short"]);
    g = { ...g, edges: g.edges.filter((e) => e.target !== nodeOf(g, "exit").id) };
    expect(graphToSpec(g).spec.exit).toEqual({ stop_loss: { type: "pct", percent: 8 } });
  });

  it("logic inputs keep their order and renumber after a removal", () => {
    let g = specToGraph(spec("rsi_mean_reversion"));
    const group = at(g, nodeOf(g, "entryLong").id, "in")!;
    const second = at(g, group, "in-1");
    g = compactLogicInputs({
      ...g,
      edges: g.edges.filter((e) => !(e.target === group && e.targetHandle === "in-0")),
    });
    expect(at(g, group, "in-0")).toBe(second);
    expect(getIn(graphToSpec(g).spec, ["entry", "long", "conditions"])).toHaveLength(1);
  });

  it("switching AND → NOT keeps the first input and flags the rest", () => {
    let g = specToGraph(spec("rsi_mean_reversion"));
    const group = at(g, nodeOf(g, "entryLong").id, "in")!;
    g = {
      ...g,
      nodes: g.nodes.map((n) =>
        n.id === group ? { ...n, data: { value: switchLogic(n.data.value, "not") } } : n,
      ),
    };
    const out = graphToSpec(g);
    expect(getIn(out.spec, ["entry", "long", "type"])).toBe("not");
    expect(getIn(out.spec, ["entry", "long", "condition", "left", "field"])).toBe("close");
    expect(out.problems).toContainEqual({
      nodeId: group,
      message: "NOT takes one input; only the first is used.",
    });
    expect(switchLogic(switchLogic({ type: "all", conditions: null }, "not"), "any")).toEqual({
      type: "any",
      conditions: null,
    });
  });

  it("maps server error paths to the deepest node", () => {
    const g = specToGraph(spec("rsi_mean_reversion"));
    const { owners } = graphToSpec(g);
    const hit = ownerOf(owners, ["entry", "long", "conditions", 1, "left", "params", "period"])!;
    expect(g.nodes.find((n) => n.id === hit.nodeId)!.type).toBe("indicator");
    expect(hit.rest).toEqual(["params", "period"]);
    expect(g.nodes.find((n) => n.id === ownerOf(owners, ["sizing", "amount"])!.nodeId)!.type).toBe(
      "settings",
    );
    expect(g.nodes.find((n) => n.id === ownerOf(owners, ["entry", "long"])!.nodeId)!.type).toBe(
      "logic",
    );
  });
});

describe("connection rules", () => {
  const g = specToGraph(spec("rsi_mean_reversion"));
  const id = (t: NodeKind, i = 0) => g.nodes.filter((n) => n.type === t)[i].id;
  const err = (source: string, target: string, targetHandle: string) =>
    connectionError(g, { source, target, targetHandle });

  it("allows values into comparisons and conditions into logic and entry/exit", () => {
    expect(err(id("price"), id("compare"), "left")).toBeNull();
    expect(err(id("compare"), id("logic"), "in-5")).toBeNull();
    expect(err(id("compare"), id("entryShort"), "in")).toBeNull();
    expect(err(id("logic", 1), id("exit"), "short")).toBeNull();
  });

  it("rejects type mismatches, missing inputs, self links and loops with a reason", () => {
    expect(err(id("logic"), id("compare"), "left")).toMatch(/compares values .* gives true\/false/);
    expect(err(id("indicator"), id("entryLong"), "in")).toMatch(/needs a condition/);
    expect(err(id("logic"), id("indicator"), "params")).toMatch(/Indicator has no input there/);
    expect(err(id("entryLong"), id("logic"), "in-0")).toMatch(/has no output/);
    expect(err(id("compare"), id("compare"), "left")).toMatch(/itself/);
    const outer = at(g, id("entryLong"), "in")!;
    expect(err(outer, outer, "in-3")).toMatch(/itself/);
    const g2 = connect(g, { source: id("logic", 1), target: outer, targetHandle: "in-2" });
    expect(
      connectionError(g2, { source: outer, target: id("logic", 1), targetHandle: "in-9" }),
    ).toMatch(/loop/);
  });

  it("NOT takes one condition; connecting to a used input replaces it", () => {
    const not: GraphNode = {
      id: "x",
      type: "logic",
      position: { x: 0, y: 0 },
      data: { value: { type: "not", condition: null } },
    };
    let g3: Graph = { nodes: [...g.nodes, not], edges: g.edges };
    g3 = connect(g3, { source: id("compare"), target: "x", targetHandle: "in-0" });
    expect(
      connectionError(g3, { source: id("compare", 1), target: "x", targetHandle: "in-1" }),
    ).toMatch(/single/);
    const replaced = connect(g3, { source: id("compare", 1), target: "x", targetHandle: "in-0" });
    expect(replaced.edges.filter((e) => e.target === "x").map((e) => e.source)).toEqual([
      id("compare", 1),
    ]);
  });
});

describe("undo / redo", () => {
  it("steps back and forward, merging rapid edits to one field", () => {
    let h = initHistory("a");
    h = push(h, "b", "field", 1000);
    h = push(h, "bc", "field", 1300); // merged with the previous edit
    h = push(h, "bcd", "other", 1400);
    expect(h.past).toEqual(["a", "bc"]);
    h = undo(h);
    expect(h.present).toBe("bc");
    h = undo(h);
    expect(h.present).toBe("a");
    expect(undo(h)).toBe(h);
    h = redo(h);
    expect(h.present).toBe("bc");
    h = push(h, "x");
    expect(h.future).toEqual([]);
  });
});
