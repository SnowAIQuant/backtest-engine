import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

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
  has_keys: true,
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

describe("KiteGate", () => {
  const page = <p>the page</p>;

  it("asks for Kite before showing anything", async () => {
    fakeApi.routes["GET /kite/status"] = reply(status());
    wrap(<KiteGate>{page}</KiteGate>);
    expect(await screen.findByRole("button", { name: "Connect Kite" })).toBeInTheDocument();
    expect(screen.queryByText("the page")).not.toBeInTheDocument();
  });

  it("asks for the user's own keys the first time, and says when they're taken", async () => {
    fakeApi.routes["GET /kite/status"] = reply(status({ has_keys: false }));
    const detail = "This Kite API key is already linked to another email.";
    fakeApi.routes["PUT /kite/keys"] = () => ({ status: 409, body: { detail } });
    wrap(<KiteGate>{page}</KiteGate>);
    await userEvent.type(await screen.findByLabelText("API key"), " mykey1 ");
    await userEvent.type(screen.getByLabelText("API secret"), "mysecret");
    await userEvent.click(screen.getByRole("button", { name: "Save and connect" }));
    expect(await screen.findByText(detail)).toBeInTheDocument();
    expect(fakeApi.calls.find((c) => c.path === "/kite/keys")!.body).toEqual({
      api_key: "mykey1",
      api_secret: "mysecret",
    });
    expect(fakeApi.calls.some((c) => c.path === "/kite/login-url")).toBe(false);
  });

  it("goes on to Kite once the keys are saved", async () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { origin: "http://x", pathname: "/stocks", search: "", assign });
    fakeApi.routes["GET /kite/status"] = reply(status({ has_keys: false }));
    fakeApi.routes["PUT /kite/keys"] = reply(status());
    fakeApi.routes["POST /kite/login-url"] = reply({ url: "https://kite.test/login" });
    wrap(<KiteGate>{page}</KiteGate>);
    await userEvent.type(await screen.findByLabelText("API key"), "mykey1");
    await userEvent.type(screen.getByLabelText("API secret"), "mysecret");
    await userEvent.click(screen.getByRole("button", { name: "Save and connect" }));
    await waitFor(() => expect(assign).toHaveBeenCalledWith("https://kite.test/login"));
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
