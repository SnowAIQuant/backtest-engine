import { describe, expect, it } from "vitest";

import type { Quote } from "@/lib/api/client";
import { liveBar } from "@/lib/live-bar";

const at = (time: string) => Date.parse(`2024-06-12T${time}+05:30`) / 1000;
const quote = (time: string, price: number, market_open = true): Quote => ({
  price,
  time: `2024-06-12T${time}+05:30`,
  market_open,
  open: 100,
  high: 105,
  low: 98,
  previous_close: 99,
  volume: 1,
});
const last = { ts: at("10:15:00"), open: 101, high: 103, low: 100, close: 102 };

describe("liveBar", () => {
  it("moves the last bar with the price", () => {
    expect(liveBar(last, quote("10:19:30", 104), 5)).toEqual({ ...last, high: 104, close: 104 });
  });
  it("starts the next bar on time, counting from 09:15", () => {
    const p = { open: 104, high: 104, low: 104, close: 104 };
    expect(liveBar(last, quote("10:20:00", 104), 5)).toEqual({ ts: at("10:20:00"), ...p });
    expect(liveBar(last, quote("11:20:00", 104), 60)).toEqual({ ts: at("11:15:00"), ...p });
  });
  it("uses the day's own range for daily bars", () => {
    const yesterday = { ...last, ts: at("09:15:00") - 86_400 };
    expect(liveBar(yesterday, quote("12:00:00", 104), null)).toEqual({
      ts: at("09:15:00"),
      open: 100,
      high: 105,
      low: 98,
      close: 104,
    });
  });
  it("ignores prices that are old or outside the session", () => {
    expect(liveBar(last, quote("10:14:00", 104), 5)).toBeNull();
    expect(liveBar(last, quote("10:19:00", 104, false), 5)).toBeNull();
    expect(liveBar(last, quote("15:30:00", 104), 5)).toBeNull();
  });
});
