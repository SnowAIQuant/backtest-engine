import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { holdoutDates, OptimiseForm } from "@/components/optimise/optimise-form";
import { OptimisationView } from "@/components/optimise/optimisation-view";
import { ParamHeatmap } from "@/components/optimise/param-heatmap";
import type { Trial } from "@/lib/api/client";
import { TEMPLATES } from "@/lib/spec/templates";
import { fakeApi } from "@/test/setup";

vi.mock("@/components/optimise/curve-chart", () => ({
  CurveChart: ({ label }: { label: string }) => <div>{label} chart</div>,
}));

const wrap = (ui: React.ReactNode) =>
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      {ui}
    </QueryClientProvider>,
  );

const rsi = TEMPLATES.find((t) => t.id === "rsi_mean_reversion")!.spec;

describe("OptimiseForm", () => {
  it("builds the request from the picked parameters", async () => {
    const onStarted = vi.fn();
    fakeApi.routes["POST /optimisations"] = () => ({ status: 202, body: { id: 7 } });
    wrap(<OptimiseForm strategyId={3} version={2} spec={rsi} onStarted={onStarted} />);
    const user = userEvent.setup();
    expect(screen.getByTestId("trial-count")).toHaveTextContent("Pick at least one");

    const row = screen
      .getAllByTestId("candidate")
      .find((r) => r.textContent?.includes("RSI(2) period"))!;
    expect(row).toHaveTextContent("2 places, varied together");
    await user.click(within(row).getByRole("checkbox"));
    const stop = within(row).getByLabelText("RSI(2) period stop");
    await user.clear(stop);
    await user.type(stop, "6");
    expect(screen.getByTestId("trial-count")).toHaveTextContent("6 combinations = 6 backtests");

    await user.click(screen.getByLabelText(/Walk-forward/));
    expect(screen.getByTestId("trial-count")).toHaveTextContent("6 combinations × 4 windows");

    await user.click(screen.getByRole("button", { name: /Start optimisation/ }));
    await waitFor(() => expect(onStarted).toHaveBeenCalledWith(7));
    const body = fakeApi.calls.find((c) => c.path === "/optimisations")!.body as Record<
      string,
      unknown
    >;
    expect(body).toMatchObject({
      strategy_id: 3,
      version: 2,
      holdout_percent: 20,
      walk_forward: { windows: 4, in_sample_percent: 75, anchored: false },
      ranges: [{ label: "RSI(2) period", start: 1, stop: 6, step: 1 }],
    });
    expect((body.ranges as { paths: unknown[] }[])[0].paths).toHaveLength(2);
  });

  it("computes the holdout like the server", () => {
    // 2020-01-01..2020-04-09 = 100 days; 20% = the last 20
    expect(holdoutDates("2020-01-01", "2020-04-09", 20)).toEqual({
      start: "2020-03-21",
      end: "2020-04-09",
      days: 20,
    });
    expect(holdoutDates("2020-01-01", "2020-04-09", 0)).toBeNull();
  });
});

const trial = (id: number, values: number[], objective: number, trades = 50): Trial => ({
  id,
  window: -1,
  values,
  start_date: "2020-01-01",
  end_date: "2021-01-01",
  status: "succeeded",
  metrics: { objective, trades, total_return: objective, sharpe: objective },
  error: null,
});

describe("ParamHeatmap", () => {
  it("rings the best cell and marks thin results", () => {
    wrap(
      <ParamHeatmap
        axes={[
          { label: "fast", values: [3, 5] },
          { label: "slow", values: [20, 30] },
        ]}
        trials={[
          trial(1, [3, 20], 0.5),
          trial(2, [5, 20], 1.2, 8),
          trial(3, [3, 30], -0.4),
          trial(4, [5, 30], 0.1),
        ]}
        format={(v) => String(v)}
        objectiveLabel="Sharpe"
        best={[5, 20]}
        minTrades={30}
      />,
    );
    const best = document.querySelector("[data-best]")!;
    expect(best).toHaveTextContent("1.2");
    expect(within(best as HTMLElement).getByLabelText("few trades")).toBeInTheDocument();
    expect(screen.getByText("-0.4")).toBeInTheDocument();
    expect(screen.getByText(/Sharpe by slow \(down\) and fast \(across\)/)).toBeInTheDocument();
  });
});

function optimisation(holdout: "hidden" | "revealed") {
  return {
    id: 9,
    strategy_id: 3,
    strategy_name: "RSI",
    version: 1,
    kind: "grid",
    status: "succeeded",
    stage: "done",
    progress: 1,
    trials_done: 4,
    trials_total: 4,
    error: null,
    created_at: "2026-01-01T00:00:00Z",
    finished_at: "2026-01-01T00:01:00Z",
    request: {
      ranges: [
        { label: "fast", paths: [], start: 3, stop: 5, step: 2 },
        { label: "slow", paths: [], start: 20, stop: 30, step: 10 },
      ],
      objective: "sharpe",
      fill_mode: "next_open",
      holdout_percent: 20,
      walk_forward: null,
    },
    periods: {
      optimise: { start: "2020-01-01", end: "2020-12-31" },
      holdout: { start: "2021-01-01", end: "2021-03-31" },
      windows: [],
    },
    skipped: [],
    min_trades: 30,
    result: {
      best: { values: [5, 20], metrics: { objective: 1.2, trades: 8 } },
      warnings: [
        { code: "isolated_peak", severity: "warning", message: "Neighbours score 0.3." },
        { code: "low_trades", severity: "warning", message: "Only 8 trades." },
      ],
    },
    holdout: {
      status: holdout,
      start: "2021-01-01",
      end: "2021-03-31",
      result:
        holdout === "revealed"
          ? { values: [5, 20], metrics: { total_return: -0.03, trades: 3 }, low_trades: true }
          : null,
      revealed_at: holdout === "revealed" ? "2026-01-02T00:00:00Z" : null,
      earlier_reveals: 0,
    },
  };
}

describe("OptimisationView", () => {
  it("warns, and reveals the holdout only on request", async () => {
    fakeApi.routes["GET /optimisations/9"] = () => ({ status: 200, body: optimisation("hidden") });
    fakeApi.routes["GET /optimisations/9/trials"] = () => ({
      status: 200,
      body: [trial(1, [3, 20], 0.5), trial(2, [5, 20], 1.2, 8)],
    });
    fakeApi.routes["POST /optimisations/9/holdout"] = () => ({
      status: 202,
      body: optimisation("revealed"),
    });
    vi.spyOn(window, "confirm").mockReturnValue(true);
    wrap(<OptimisationView id={9} />);

    expect(await screen.findByText("Best parameters sit on an isolated peak")).toBeInTheDocument();
    expect(screen.getByText("Too few trades to trust")).toBeInTheDocument();
    expect(screen.getByTestId("best-values")).toHaveTextContent("fast 5, slow 20");
    expect(await screen.findByTestId("heatmap")).toBeInTheDocument();

    const holdout = screen.getByTestId("holdout");
    expect(fakeApi.calls.some((c) => c.path.endsWith("/holdout"))).toBe(false);
    await userEvent.click(within(holdout).getByRole("button", { name: /Reveal holdout/ }));
    expect(await within(holdout).findByText(/Too few trades on the holdout/)).toBeInTheDocument();
    expect(fakeApi.calls.filter((c) => c.path.endsWith("/holdout"))).toHaveLength(1);
  });
});
