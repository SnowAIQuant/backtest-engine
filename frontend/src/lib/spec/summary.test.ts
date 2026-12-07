import { describe, expect, it } from "vitest";

import { describeCondition, summarize } from "@/lib/spec/summary";
import { TEMPLATES } from "@/lib/spec/templates";

const spec = (id: string) => TEMPLATES.find((t) => t.id === id)!.spec;
const rsi = (period: number) => ({
  type: "indicator",
  ind: "RSI",
  params: { period },
  source: "close",
});

describe("summary", () => {
  it("reads like the plan's example", () => {
    const rule = {
      type: "all",
      conditions: [
        {
          type: "compare",
          left: rsi(14),
          op: "crosses_below",
          right: { type: "constant", value: 30 },
        },
        {
          type: "compare",
          left: { type: "price", field: "close" },
          op: "gt",
          right: { type: "indicator", ind: "SMA", params: { period: 200 }, source: "close" },
        },
      ],
    };
    expect(describeCondition(rule)).toBe("RSI(14) crosses below 30 AND Close is above SMA(200)");
  });

  it("parenthesises nested groups and shows NOT, outputs, sources and offsets", () => {
    const rule = {
      type: "any",
      conditions: [
        { type: "compare", left: rsi(2), op: "gt", right: { type: "constant", value: 70 } },
        {
          type: "all",
          conditions: [
            {
              type: "not",
              condition: {
                type: "compare",
                left: { type: "price", field: "close" },
                op: "gt",
                right: { type: "price", field: "high", offset: 1 },
              },
            },
            {
              type: "compare",
              left: { type: "price", field: "volume" },
              op: "gt",
              right: {
                type: "indicator",
                ind: "SMA",
                params: { period: 20 },
                source: "volume",
                offset: 2,
              },
            },
          ],
        },
      ],
    };
    expect(describeCondition(rule)).toBe(
      "RSI(2) is above 70 OR (NOT (Close is above High 1 bar ago) AND Volume is above SMA(20) of Volume 2 bars ago)",
    );
  });

  it("summarises a whole template", () => {
    const lines = Object.fromEntries(
      summarize(spec("bollinger_breakout")).map((l) => [l.label, l.text]),
    );
    expect(lines.Buy).toBe(
      "Buy when Close crosses above BBANDS(20, 2) upper AND Volume is above SMA(20) of Volume",
    );
    expect(lines.Sell).toBe("Sell when Close is below BBANDS(20, 2) middle");
    expect(lines.Exits).toBe("Stop loss 2 × ATR(14) · target 2R");
    expect(lines.Size).toBe("Risk 1% of equity per trade (to the stop)");
    expect(lines.Trade).toBe("TATAMOTORS, M&M on 1h bars, delivery");
  });
});
