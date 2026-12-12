import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { KiteCard } from "@/components/kite/kite-card";
import { KiteReturn } from "@/components/kite/kite-return";
import { fakeApi } from "@/test/setup";

const nav = vi.hoisted(() => ({ query: "", replace: vi.fn() }));
vi.mock("next/navigation", () => ({
  useRouter: () => nav,
  useSearchParams: () => new URLSearchParams(nav.query),
}));

const wrap = (ui: React.ReactNode) =>
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      {ui}
    </QueryClientProvider>,
  );

const status = (extra: object = {}) => ({
  configured: true,
  connected: false,
  kite_user: null,
  expires_at: null,
  download: null,
  ...extra,
});
const connected = {
  connected: true,
  kite_user: "AB1234",
  expires_at: "2026-12-13T00:30:00Z",
};
const reply = (body: unknown) => () => ({ status: 200, body });

beforeEach(() => {
  nav.replace.mockClear();
  fakeApi.routes["GET /instruments"] = reply([
    { exchange: "NSE", symbol: "TCS", key: "NSE:TCS" },
    { exchange: "BSE", symbol: "SBIN", key: "BSE:SBIN" },
  ]);
});

describe("KiteCard", () => {
  it("says how to set it up when the server has no keys", async () => {
    fakeApi.routes["GET /kite/status"] = reply(status({ configured: false }));
    wrap(<KiteCard />);
    expect(await screen.findByText(/Not set up on this server/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Connect Kite" })).not.toBeInTheDocument();
  });

  it("offers the download only once connected, with the loaded symbols filled in", async () => {
    fakeApi.routes["GET /kite/status"] = reply(status(connected));
    fakeApi.routes["POST /kite/download"] = reply(
      status({
        ...connected,
        download: {
          status: "failed",
          timeframe: "1d",
          total: 2,
          current: null,
          results: [
            { symbol: "TCS", bars: 2500, error: null },
            { symbol: "BSE:SBIN", bars: 0, error: "not on Kite" },
          ],
          error: null,
          finished_at: "2026-12-12T10:00:00Z",
        },
      }),
    );
    wrap(<KiteCard />);
    await screen.findByDisplayValue("TCS, BSE:SBIN");
    await userEvent.click(screen.getByRole("button", { name: "Download prices" }));
    expect(await screen.findByTestId("kite-job")).toHaveTextContent("1 of 2 symbols, 2,500 bars");
    expect(screen.getByText(/BSE:SBIN: not on Kite/)).toBeInTheDocument();
    expect(fakeApi.calls.find((c) => c.path === "/kite/download")!.body).toEqual({
      symbols: ["TCS", "BSE:SBIN"],
      timeframe: "1d",
      start: "2015-01-01",
    });
  });
});

describe("KiteReturn", () => {
  it("finishes the login once and goes back to Settings", async () => {
    nav.query = "action=login&status=success&request_token=abc&state=xyz";
    fakeApi.routes["POST /kite/session"] = reply(status(connected));
    wrap(<KiteReturn />);
    await waitFor(() => expect(nav.replace).toHaveBeenCalledWith("/settings"));
    const sent = fakeApi.calls.filter((c) => c.path === "/kite/session");
    expect(sent.map((c) => c.body)).toEqual([{ request_token: "abc", state: "xyz" }]);
  });

  it("explains a cancelled login without calling the server", () => {
    nav.query = "status=cancelled";
    wrap(<KiteReturn />);
    expect(screen.getByText(/wasn't completed/)).toBeInTheDocument();
    expect(fakeApi.calls).toHaveLength(0);
  });
});
