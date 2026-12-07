import { describe, expect, it } from "vitest";

import { getIn, insertIn, moveIn, removeIn, setIn } from "@/lib/spec/path";

describe("path edits", () => {
  const doc = { a: 1, b: { c: [10, 20, 30], d: "x" }, e: true };

  it("replaces one value, keeping key order and untouched branches", () => {
    const next = setIn(doc, ["b", "d"], "y");
    expect(JSON.stringify(next)).toBe('{"a":1,"b":{"c":[10,20,30],"d":"y"},"e":true}');
    expect(next.b.c).toBe(doc.b.c); // shared, not copied
    expect(doc.b.d).toBe("x"); // the original is not mutated
  });

  it("deletes with undefined and creates missing objects", () => {
    expect(removeIn(doc, ["b", "d"])).toEqual({ a: 1, b: { c: [10, 20, 30] }, e: true });
    expect(removeIn(doc, ["b", "c", 1])).toEqual({ a: 1, b: { c: [10, 30], d: "x" }, e: true });
    expect(removeIn(doc, ["zz"])).toBe(doc);
    expect(setIn({}, ["x", "y"], 1)).toEqual({ x: { y: 1 } });
  });

  it("moves and inserts array items", () => {
    expect(getIn(moveIn(doc, ["b", "c"], 0, 2), ["b", "c"])).toEqual([20, 30, 10]);
    expect(moveIn(doc, ["b", "c"], 0, -1)).toBe(doc);
    expect(getIn(insertIn(doc, ["b", "c"], 1, 15), ["b", "c"])).toEqual([10, 15, 20, 30]);
  });
});
