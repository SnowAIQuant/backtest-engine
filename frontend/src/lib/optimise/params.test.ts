import { describe, expect, it } from "vitest";

import { candidateParams, countValues, defaultRange, rangeValues } from "@/lib/optimise/params";
import { getIn } from "@/lib/spec/path";
import { TEMPLATES } from "@/lib/spec/templates";

const spec = (id: string) => TEMPLATES.find((t) => t.id === id)!.spec;

describe("candidateParams", () => {
  it("links identical indicator uses across entry and exit", () => {
    const rsi = spec("rsi_mean_reversion");
    const found = candidateParams(rsi);
    const rsiPeriod = found.find((c) => c.label === "RSI(2) period")!;
    expect(rsiPeriod.paths).toHaveLength(2);
    expect(rsiPeriod.uses).toEqual(["long entry", "long exit"]);
    expect(rsiPeriod.integer).toBe(true);
    for (const p of rsiPeriod.paths) expect(getIn(rsi, p)).toBe(2);
    expect(found.find((c) => c.label === "SMA(200) period")!.paths).toHaveLength(1);
    // constants are separate, one per place
    const constants = found.filter((c) => c.group === "Numbers in rules");
    expect(constants.map((c) => c.value).sort()).toEqual([10, 70]);
    expect(found.find((c) => c.label === "Time exit bars")!.value).toBe(10);
  });

  it("every path points at the number it claims, in every template", () => {
    for (const t of TEMPLATES) {
      for (const c of candidateParams(t.spec)) {
        for (const p of c.paths) expect(getIn(t.spec, p)).toBe(c.value);
      }
    }
  });

  it("finds exit distances", () => {
    const labels = candidateParams(spec("bollinger_breakout")).map((c) => c.label);
    expect(labels.some((l) => l.startsWith("Stop loss"))).toBe(true);
    expect(labels.some((l) => l.startsWith("Target"))).toBe(true);
  });
});

describe("ranges", () => {
  it("counts and lists values like the server", () => {
    expect(rangeValues(10, 20, 2)).toEqual([10, 12, 14, 16, 18, 20]);
    expect(rangeValues(0.1, 0.3, 0.1)).toEqual([0.1, 0.2, 0.3]);
    expect(countValues(10, 19, 4)).toBe(3);
    expect(countValues(5, 1, 1)).toBe(0);
    expect(countValues(1, 5, 0)).toBe(0);
  });

  it("suggests a range around the current value", () => {
    expect(defaultRange({ value: 14, integer: true } as never)).toEqual({
      start: 8,
      stop: 20,
      step: 3,
    });
    expect(defaultRange({ value: 2, integer: true } as never)).toEqual({
      start: 1,
      stop: 5,
      step: 1,
    });
    const r = defaultRange({ value: 2, integer: false } as never);
    expect(rangeValues(r.start, r.stop, r.step)).toContain(2);
  });
});
