import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { StrategyBuilder } from "@/components/builder/strategy-builder";
import { type JsonObject, setIn } from "@/lib/spec/path";
import { cloneSpec, TEMPLATES } from "@/lib/spec/templates";
import { fakeApi } from "@/test/setup";

const original = () => cloneSpec(TEMPLATES.find((t) => t.id === "ema_crossover")!.spec);
const withStop = (percent: number) =>
  setIn(original(), ["exit", "stop_loss"], { type: "pct", percent }) as JsonObject;

function proposal(spec: JsonObject | null, extra: Record<string, unknown> = {}) {
  return {
    status: spec ? "ok" : "unsupported",
    spec,
    explanation: "Same crossover, with a 2% stop-loss instead of 8%.",
    assumptions: [
      {
        path: ["exit", "stop_loss"],
        location: "exit.stop_loss",
        message: "A 2% stop from the entry price.",
      },
      { path: ["sizing"], location: "sizing", message: "Sizing kept as it was." },
      { path: [], location: "", message: "Everything else is unchanged." },
    ],
    unsupported: [],
    warnings: [],
    model: "claude-test",
    attempts: 1,
    request_id: 1,
    ...extra,
  };
}

function setup(initial: JsonObject = original()) {
  const onSave = vi.fn(async (spec: JsonObject) => spec);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <StrategyBuilder initial={initial} saveLabel="Save" onSave={onSave} />
    </QueryClientProvider>,
  );
  return { onSave, user: userEvent.setup() };
}

async function ask(user: ReturnType<typeof userEvent.setup>, text: string) {
  await user.type(screen.getByLabelText("Strategy description"), text);
  await user.click(screen.getByRole("button", { name: /Propose/ }));
}

const aiCalls = () => fakeApi.calls.filter((c) => c.path === "/ai/strategy-from-text");

async function save(user: ReturnType<typeof userEvent.setup>, onSave: ReturnType<typeof vi.fn>) {
  await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Valid"));
  await user.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(onSave).toHaveBeenCalledTimes(1));
  return onSave.mock.calls[0][0] as JsonObject;
}

describe("Describe your strategy", () => {
  it("a follow-up is reviewed, with its assumptions marked, and only Accept applies it", async () => {
    fakeApi.ai = () => ({ status: 200, body: proposal(withStop(2)) });
    const { onSave, user } = setup();
    await ask(user, "make the stop-loss 2%");

    // the current spec went with the request
    expect(aiCalls()[0].body).toEqual({ text: "make the stop-loss 2%", current_spec: original() });

    const review = await screen.findByTestId("ai-review");
    expect(within(review).getByText("Not applied yet")).toBeInTheDocument();
    expect(within(review).getByTestId("ai-explanation")).toHaveTextContent("2% stop-loss");
    // what changes, before and after
    const changes = within(review).getByRole("region", { name: "Changes" });
    expect(changes).toHaveTextContent("Stop loss 8%");
    expect(changes).toHaveTextContent("Stop loss 2%");
    // assumptions: listed, and the field they are about is marked
    const assumptions = within(review).getByRole("region", { name: "Assumptions" });
    expect(assumptions).toHaveTextContent("A 2% stop from the entry price.");
    expect(assumptions).toHaveTextContent("Everything else is unchanged.");
    await waitFor(() => expect(review.querySelector("[data-ai-assumption='1']")).not.toBeNull());
    // an assumption about a whole section marks the section
    expect(review.querySelector(`[data-path='["sizing"]']`)).toHaveAttribute(
      "data-ai-assumption",
      "2",
    );
    // the proposal is shown read-only, and nothing can be saved until it's accepted or discarded
    expect(screen.getByRole("group", { name: "Proposed strategy (read-only)" })).toBeDisabled();
    expect(screen.getByText("Summary of the proposal")).toBeInTheDocument();
    expect(screen.getByTestId("summary")).toHaveTextContent("Stop loss 2%");
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();

    await user.click(within(review).getByRole("button", { name: "Accept" }));
    expect(screen.queryByTestId("ai-review")).toBeNull();
    expect(screen.getByTestId("summary")).toHaveTextContent("Stop loss 2%");
    expect(await save(user, onSave)).toEqual(withStop(2));
  });

  it("Discard leaves the draft as it was", async () => {
    fakeApi.ai = () => ({ status: 200, body: proposal(withStop(2)) });
    const { onSave, user } = setup();
    await ask(user, "make the stop-loss 2%");
    await user.click(await screen.findByRole("button", { name: "Discard" }));
    expect(screen.queryByTestId("ai-review")).toBeNull();
    expect(await save(user, onSave)).toEqual(original());
  });

  it("refining a proposal sends the proposal, and Start over sends no spec", async () => {
    let n = 0;
    fakeApi.ai = () => ({ status: 200, body: proposal(withStop(++n + 1)) });
    const { user } = setup();
    await ask(user, "make the stop-loss 2%");
    await screen.findByTestId("ai-review");
    await ask(user, "actually 3%");
    await waitFor(() => expect(aiCalls()).toHaveLength(2));
    expect(aiCalls()[1].body).toEqual({ text: "actually 3%", current_spec: withStop(2) });

    await user.click(screen.getByRole("radio", { name: "Start over" }));
    await ask(user, "something new");
    await waitFor(() => expect(aiCalls()).toHaveLength(3));
    expect(aiCalls()[2].body).toEqual({ text: "something new", current_spec: null });
  });

  it("an unsupported request explains why and changes nothing", async () => {
    fakeApi.ai = () => ({
      status: 200,
      body: proposal(null, {
        explanation: "The platform can't read news.",
        assumptions: [],
        unsupported: ["Buying on CEO tweets"],
      }),
    });
    const { user } = setup();
    await ask(user, "buy when the CEO tweets");
    const box = screen.getByTestId("ai-assistant");
    expect(await within(box).findByText(/can’t be built/)).toBeInTheDocument();
    expect(box).toHaveTextContent("The platform can't read news.");
    expect(box).toHaveTextContent("Buying on CEO tweets");
    expect(screen.queryByTestId("ai-review")).toBeNull();
  });

  it("shows the server's error, with the last problems", async () => {
    fakeApi.ai = () => ({
      status: 422,
      body: {
        detail: {
          message: "The AI couldn't produce a valid strategy after 3 attempts.",
          errors: [{ path: ["sizing"], location: "sizing", message: "unknown type 'lots'" }],
        },
      },
    });
    const { user } = setup();
    await ask(user, "trade in lots");
    const alert = await within(screen.getByTestId("ai-assistant")).findByRole("alert");
    expect(alert).toHaveTextContent("after 3 attempts");
    expect(alert).toHaveTextContent("unknown type 'lots'");
  });
});

describe("a new strategy written from scratch", () => {
  it("opens in review with nothing to compare against, and Accept fills the draft", async () => {
    const written = withStop(2);
    const onSave = vi.fn(async (spec: JsonObject) => spec);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const blank = setIn(original(), ["metadata", "name"], "placeholder") as JsonObject;
    render(
      <QueryClientProvider client={client}>
        <StrategyBuilder
          initial={blank}
          initialProposal={proposal(written) as never}
          saveLabel="Save"
          onSave={onSave}
        />
      </QueryClientProvider>,
    );
    const user = userEvent.setup();
    const review = screen.getByTestId("ai-review");
    expect(within(review).queryByRole("region", { name: "Changes" })).toBeNull();
    // with nothing accepted yet, a follow-up refines the proposal
    expect(screen.getByRole("radio", { name: "Refine the proposal" })).toBeChecked();
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    await user.click(within(review).getByRole("button", { name: "Accept" }));
    expect(await save(user, onSave)).toEqual(written);
  });
});
