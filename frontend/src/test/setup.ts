/**
 * Test setup: a fake API behind fetch (installed before the client module captures fetch).
 * Tests change `fakeApi.validate` to return problems, and `fakeApi.ai` to script the AI.
 */
import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, vi } from "vitest";

import indicators from "@/test/indicators.json";

type Validation = { valid: boolean; errors: unknown[]; warnings: unknown[] };

const valid = (): Validation => ({ valid: true, errors: [], warnings: [] });

type Reply = { status: number; body: unknown };
const notFound = (): Reply => ({ status: 404, body: { detail: "not found" } });

export const fakeApi = {
  validate: valid as (spec: unknown) => Validation,
  /** POST /ai/strategy-from-text */
  ai: notFound as (body: unknown) => Reply,
  /** Extra routes by "METHOD /path", e.g. "GET /optimisations/1". */
  routes: {} as Record<string, (body: unknown) => Reply>,
  calls: [] as { method: string; path: string; body: unknown }[],
};

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

vi.stubGlobal("fetch", async (input: Request | string, init?: RequestInit) => {
  const req = typeof input === "string" ? new Request(input, init) : input;
  const url = new URL(req.url);
  const text = req.method === "GET" ? "" : await req.text();
  const body: unknown = text ? JSON.parse(text) : undefined;
  fakeApi.calls.push({ method: req.method, path: url.pathname, body });
  const route = fakeApi.routes[`${req.method} ${url.pathname}`];
  if (route) {
    const r = route(body);
    return json(r.body, r.status);
  }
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
      return json({ total: 0, items: [] });
    case "/strategies/validate":
      return json(fakeApi.validate((body as { spec: unknown }).spec));
    case "/ai/strategy-from-text": {
      const r = fakeApi.ai(body);
      return json(r.body, r.status);
    }
    default:
      return json({ detail: "not found" }, 404);
  }
});

afterEach(() => {
  cleanup();
  fakeApi.calls = [];
  fakeApi.validate = valid;
  fakeApi.ai = notFound;
  fakeApi.routes = {};
});

// React Flow needs a few layout APIs that jsdom lacks (see reactflow.dev "Testing").
class ResizeObserverStub {
  constructor(private cb: ResizeObserverCallback) {}
  observe(target: Element) {
    this.cb(
      [
        {
          target,
          borderBoxSize: [{ inlineSize: 800, blockSize: 600 }],
        } as unknown as ResizeObserverEntry,
      ],
      this as unknown as ResizeObserver,
    );
  }
  unobserve() {}
  disconnect() {}
}
class DOMMatrixReadOnlyStub {
  m22: number;
  constructor(transform?: string) {
    const scale = transform?.match(/scale\(([\d.]+)\)/)?.[1];
    this.m22 = scale !== undefined ? Number(scale) : 1;
  }
}
vi.stubGlobal("ResizeObserver", ResizeObserverStub);
vi.stubGlobal("DOMMatrixReadOnly", DOMMatrixReadOnlyStub);
Object.defineProperties(HTMLElement.prototype, {
  offsetHeight: {
    get() {
      return 600;
    },
    configurable: true,
  },
  offsetWidth: {
    get() {
      return 800;
    },
    configurable: true,
  },
});
(SVGElement.prototype as unknown as { getBBox: () => DOMRect }).getBBox = () =>
  ({ x: 0, y: 0, width: 0, height: 0 }) as DOMRect;
