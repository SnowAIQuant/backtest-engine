/**
 * Test setup: a fake API behind fetch (installed before the client module captures fetch).
 * Tests change `fakeApi.validate` to return problems.
 */
import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, vi } from "vitest";

import indicators from "@/test/indicators.json";

type Validation = { valid: boolean; errors: unknown[]; warnings: unknown[] };

const valid = (): Validation => ({ valid: true, errors: [], warnings: [] });

export const fakeApi = {
  validate: valid as (spec: unknown) => Validation,
  calls: [] as { method: string; path: string; body: unknown }[],
};

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

vi.stubGlobal("fetch", async (input: Request | string, init?: RequestInit) => {
  const req = typeof input === "string" ? new Request(input, init) : input;
  const url = new URL(req.url);
  const body = req.method === "GET" ? undefined : await req.json();
  fakeApi.calls.push({ method: req.method, path: url.pathname, body });
  switch (url.pathname) {
    case "/indicators":
      return json(indicators);
    case "/charges-profiles":
      return json([
        { name: "none", description: "No charges", segment: "any" },
        {
          name: "zerodha_equity_delivery",
          description: "Zerodha delivery",
          segment: "equity_delivery",
        },
        {
          name: "zerodha_equity_intraday",
          description: "Zerodha intraday",
          segment: "equity_intraday",
        },
      ]);
    case "/instruments":
      return json([]);
    case "/strategies/validate":
      return json(fakeApi.validate((body as { spec: unknown }).spec));
    default:
      return json({ detail: "not found" }, 404);
  }
});

afterEach(() => {
  cleanup();
  fakeApi.calls = [];
  fakeApi.validate = valid;
});
