import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { KiteCard } from "@/components/kite/kite-card";
import { KiteGate } from "@/components/kite/kite-gate";
import { KiteReturn } from "@/components/kite/kite-return";
import { fakeApi } from "@/test/setup";

const nav = vi.hoisted(() => ({ query: "", pathname: "/", replace: vi.fn() }));
vi.mock("next/navigation", () => ({
  useRouter: () => nav,
  usePathname: () => nav.pathname,
  useSearchParams: () => new URLSearchParams(nav.query),
}));

function wrap(ui: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
  return client;
}

const status = (extra: object = {}) => ({
  configured: true,
  connected: false,
  kite_user: null,
  expires_at: null,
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
  nav.pathname = "/strategies";
  sessionStorage.clear();
});

describe("KiteCard", () => {
  it("says how to set it up when the server has no keys", async () => {
    fakeApi.routes["GET /kite/status"] = reply(status({ configured: false }));
    wrap(<KiteCard />);
    expect(await screen.findByText(/set up on this server yet/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Connect Kite" })).not.toBeInTheDocument();
  });
});

describe("KiteGate", () => {
  const page = <p>the page</p>;

  it("asks for Kite before showing anything", async () => {
    fakeApi.routes["GET /kite/status"] = reply(status());
    wrap(<KiteGate>{page}</KiteGate>);
    expect(await screen.findByRole("button", { name: "Connect Kite" })).toBeInTheDocument();
    expect(screen.queryByText("the page")).not.toBeInTheDocument();
  });

  it("leaves Settings and Learn open", () => {
    nav.pathname = "/settings/kite";
    fakeApi.routes["GET /kite/status"] = reply(status());
    wrap(<KiteGate>{page}</KiteGate>);
    expect(screen.getByText("the page")).toBeInTheDocument();
  });

  it("keeps an open page, with a notice, when the login ends", async () => {
    fakeApi.routes["GET /kite/status"] = reply(status(connected));
    const client = wrap(
      <KiteGate>
        <input aria-label="draft" />
      </KiteGate>,
    );
    await userEvent.type(await screen.findByLabelText("draft"), "unsaved");
    fakeApi.routes["GET /kite/status"] = reply(status());
    await client.invalidateQueries();
    expect(await screen.findByText(/login has ended/)).toBeInTheDocument();
    expect(screen.getByLabelText("draft")).toHaveValue("unsaved");
  });
});

describe("KiteReturn", () => {
  it("finishes the login once and goes back to where the user was", async () => {
    sessionStorage.setItem("kite-return-to", "/stocks/TCS");
    nav.query = "action=login&status=success&request_token=abc&state=xyz";
    fakeApi.routes["POST /kite/session"] = reply(status(connected));
    wrap(<KiteReturn />);
    await waitFor(() => expect(nav.replace).toHaveBeenCalledWith("/stocks/TCS"));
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
