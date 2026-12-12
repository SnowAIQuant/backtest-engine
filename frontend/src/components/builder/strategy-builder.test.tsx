import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { StrategyBuilder } from "@/components/builder/strategy-builder";
import { getIn, type JsonObject, setIn } from "@/lib/spec/path";
import { cloneSpec, TEMPLATES } from "@/lib/spec/templates";
import { fakeApi } from "@/test/setup";

const template = (id: string) => TEMPLATES.find((t) => t.id === id)!.spec;

function renderBuilder(initial: JsonObject) {
  const onSave = vi.fn(async (spec: JsonObject) => spec);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <StrategyBuilder initial={initial} saveLabel="Save" onSave={onSave} />
    </QueryClientProvider>,
  );
  return { onSave, user: userEvent.setup() };
}

const ready = () => waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Valid"));
const field = (path: unknown[]) =>
  document.querySelector<HTMLElement>(`[data-field='${JSON.stringify(path)}']`)!;
const region = (path: unknown[]) =>
  document.querySelector<HTMLElement>(`[data-path='${JSON.stringify(path)}']`)!;

async function save(user: ReturnType<typeof userEvent.setup>, onSave: ReturnType<typeof vi.fn>) {
  await ready();
  await user.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(onSave).toHaveBeenCalledTimes(1));
  return onSave.mock.calls[0][0] as JsonObject;
}

describe("round trip: load a template, change nothing, save", () => {
  it.each(TEMPLATES.map((t) => [t.id]))("%s saves identical JSON", async (id) => {
    const original = template(id);
    const { onSave, user } = renderBuilder(cloneSpec(original));
    // every section rendered (the form really bound the whole spec)
    expect(screen.getByLabelText("Strategy name")).toHaveValue(
      getIn(original, ["metadata", "name"]) as string,
    );
    const saved = await save(user, onSave);
    expect(JSON.stringify(saved)).toBe(JSON.stringify(original)); // same values and key order
    expect(saved).toEqual(original);
  });

  it("validated the unchanged spec with the server", async () => {
    const { onSave, user } = renderBuilder(cloneSpec(template("ema_crossover")));
    await save(user, onSave);
    const call = fakeApi.calls.find((c) => c.path === "/strategies/validate");
    expect(call?.body).toEqual({ spec: template("ema_crossover") });
  });
});

describe("editing changes exactly the edited value", () => {
  it("a number field", async () => {
    const original = template("rsi_mean_reversion");
    const { onSave, user } = renderBuilder(cloneSpec(original));
    const path = ["entry", "long", "conditions", 1, "right", "value"];
    const input = field(path);
    expect(screen.getAllByLabelText("Right value")).toContain(input); // labelled
    await user.clear(input);
    await user.type(input, "5");
    expect(screen.getByTestId("summary")).toHaveTextContent("RSI(2) is below 5");
    const saved = await save(user, onSave);
    expect(JSON.stringify(saved)).toBe(JSON.stringify(setIn(original, path, 5)));
  });

  it("AND / OR toggle, N bars ago, indicator change", async () => {
    const original = template("rsi_mean_reversion");
    const { onSave, user } = renderBuilder(cloneSpec(original));
    const entry = region(["entry", "long"]);
    await user.click(within(entry).getByRole("radio", { name: "ANY (OR)" }));
    const offset = field(["entry", "long", "conditions", 0, "left", "offset"]);
    await user.type(offset, "3");
    await user.selectOptions(field(["entry", "long", "conditions", 0, "right", "ind"]), "EMA");
    let expected = setIn(original, ["entry", "long", "type"], "any");
    expected = setIn(expected, ["entry", "long", "conditions", 0, "left", "offset"], 3);
    expected = setIn(expected, ["entry", "long", "conditions", 0, "right"], {
      type: "indicator",
      ind: "EMA",
      params: { period: 20 },
      source: "close",
    });
    expect(await save(user, onSave)).toEqual(expected);
  });

  it("add, duplicate, reorder and remove rows", async () => {
    const original = template("rsi_mean_reversion");
    const { onSave, user } = renderBuilder(cloneSpec(original));
    const entry = () => region(["entry", "long"]);
    const [first, second] = getIn(original, ["entry", "long", "conditions"]) as JsonObject[];
    await user.click(within(entry()).getByRole("button", { name: "Duplicate condition 2" }));
    await user.click(within(entry()).getByRole("button", { name: "Move up condition 2" }));
    await user.click(within(entry()).getByRole("button", { name: "Remove condition 3" }));
    await user.click(within(entry()).getByRole("button", { name: "Negate condition 1" }));
    const saved = await save(user, onSave);
    expect(getIn(saved, ["entry", "long", "conditions"])).toEqual([
      { type: "not", condition: second },
      first,
    ]);
    expect(setIn(saved, ["entry"], original.entry)).toEqual(original); // nothing else changed
  });

  it("nests groups at most three deep", async () => {
    const { user } = renderBuilder(cloneSpec(template("rsi_mean_reversion")));
    await user.click(
      within(region(["entry", "long"])).getAllByRole("button", { name: "Group" })[0],
    );
    const level2 = region(["entry", "long", "conditions", 2]);
    await user.click(within(level2).getByRole("button", { name: "Group" }));
    const level3 = region(["entry", "long", "conditions", 2, "conditions", 1]);
    expect(within(level3).getByRole("button", { name: "Group" })).toBeDisabled();
    expect(screen.getByTestId("summary")).toHaveTextContent(
      "Buy when Close is above SMA(200) AND RSI(2) is below 10 AND (Close is above SMA(20) OR Close is above SMA(20))",
    );
  });

  it("a single comparison grows into an AND group", async () => {
    const original = template("ema_crossover");
    const { onSave, user } = renderBuilder(cloneSpec(original));
    await user.click(within(region(["entry", "long"])).getByRole("button", { name: "AND" }));
    const saved = await save(user, onSave);
    const rule = getIn(saved, ["entry", "long"]) as JsonObject;
    expect(rule.type).toBe("all");
    expect((rule.conditions as JsonObject[])[0]).toEqual(getIn(original, ["entry", "long"]));
  });
});

describe("server problems", () => {
  it("are shown next to the field at their path, and listed", async () => {
    const path = ["entry", "long", "conditions", 1, "right", "value"];
    fakeApi.validate = () => ({
      valid: false,
      errors: [{ path, location: "entry.long.conditions[1].right.value", message: "too small" }],
      warnings: [],
    });
    const { onSave, user } = renderBuilder(cloneSpec(template("rsi_mean_reversion")));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("1 problem to fix"));
    expect(within(region(path)).getByRole("alert")).toHaveTextContent("too small");
    expect(
      screen.getByRole("button", { name: /entry\.long\.conditions\[1\]\.right\.value too small/ }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Save" })).catch(() => {});
    expect(onSave).not.toHaveBeenCalled();
  });
});

describe("Rules ⇄ Visual tabs edit the same spec", () => {
  const tab = (name: string) => screen.getByRole("tab", { name });

  it.each(TEMPLATES.map((t) => [t.id]))(
    "%s survives Rules → Visual → JSON → Rules unchanged",
    async (id) => {
      const original = template(id);
      const { onSave, user } = renderBuilder(cloneSpec(original));
      await user.click(tab("Visual"));
      await waitFor(() => expect(document.querySelector(".react-flow")).not.toBeNull());
      await user.click(tab("JSON"));
      await user.click(tab("Rules"));
      const saved = await save(user, onSave);
      expect(JSON.stringify(saved)).toBe(JSON.stringify(original));
    },
  );

  it("an edit in a node shows up in Rules, and undo takes it back", async () => {
    const original = template("ema_crossover");
    const { onSave, user } = renderBuilder(cloneSpec(original));
    await user.click(tab("Visual"));
    const ops = await screen.findAllByLabelText("Comparison");
    expect(ops).toHaveLength(2);
    // the entry comparison: crosses_above -> gt
    const entryOp = ops.find((o) => (o as HTMLSelectElement).value === "crosses_above")!;
    await user.selectOptions(entryOp, "gt");
    expect(screen.getByTestId("summary")).toHaveTextContent("Buy when EMA(20) is above EMA(50)");
    await user.click(tab("Rules"));
    expect(field(["entry", "long", "op"])).toHaveValue("gt");
    await user.click(tab("Visual"));
    await user.click(screen.getByRole("button", { name: "Undo" }));
    expect(screen.getByTestId("summary")).toHaveTextContent(
      "Buy when EMA(20) crosses above EMA(50)",
    );
    await user.click(screen.getByRole("button", { name: "Redo" }));
    expect(screen.getByTestId("summary")).toHaveTextContent("Buy when EMA(20) is above EMA(50)");
    const saved = await save(user, onSave);
    expect(JSON.stringify(saved)).toBe(
      JSON.stringify(setIn(original, ["entry", "long", "op"], "gt")),
    );
  });

  it("server problems appear on the node they belong to", async () => {
    fakeApi.validate = () => ({
      valid: false,
      errors: [
        {
          path: ["entry", "long", "conditions", 1, "left", "params", "period"],
          location: "entry.long.conditions[1].left.params.period",
          message: "Input should be greater than or equal to 1",
        },
      ],
      warnings: [],
    });
    const { user } = renderBuilder(cloneSpec(template("rsi_mean_reversion")));
    await user.click(tab("Visual"));
    await waitFor(() =>
      expect(document.querySelector(".react-flow")).toHaveTextContent(
        "Input should be greater than or equal to 1",
      ),
    );
    expect(document.querySelector(".react-flow [aria-invalid=true]")).toHaveValue("2");
  });
});
