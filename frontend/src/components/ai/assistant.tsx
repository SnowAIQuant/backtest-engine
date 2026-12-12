"use client";

import { Loader2, Sparkles } from "lucide-react";
import { useId, useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import { type AiProposal, ApiError } from "@/lib/api/client";
import type { JsonObject } from "@/lib/spec/path";
import { useAiStrategy } from "@/lib/queries";

const EXAMPLES = [
  "Buy HDFCBANK when the 20-day EMA crosses above the 50-day EMA, sell on the opposite cross, 3% stop-loss.",
  "RSI(2) mean reversion on RELIANCE: buy below 10 when price is above the 200 SMA, exit above 70.",
  "Intraday opening-range breakout on TCS with 5-minute bars, square off at 15:15.",
];

/**
 * "Describe your strategy": sends the text (and, for a follow-up, the spec to change) to the
 * AI endpoint. A result is only handed to `onProposal`; the caller shows it for review.
 */
export function AiAssistant({
  base,
  reviewing = false,
  initialText = "",
  onProposal,
}: {
  /** The spec a follow-up changes; null when there is nothing to change yet. */
  base: JsonObject | null;
  /** A proposal is on screen: follow-ups refine it instead of the saved draft. */
  reviewing?: boolean;
  initialText?: string;
  /** `modified`: the proposal changes `base` (false when it starts over). */
  onProposal: (proposal: AiProposal, modified: boolean) => void;
}) {
  const id = useId();
  const [text, setText] = useState(initialText);
  const [fresh, setFresh] = useState(base === null);
  const [declined, setDeclined] = useState<AiProposal | null>(null);
  const ai = useAiStrategy();
  const modifying = base !== null && !fresh;

  function submit() {
    const t = text.trim();
    if (t.length < 3 || ai.isPending) return;
    setDeclined(null);
    ai.mutate(
      { text: t, current_spec: modifying ? base : null },
      {
        onSuccess: (p) => {
          if (p.status === "ok" && p.spec) {
            setText("");
            onProposal(p, modifying);
          } else {
            setDeclined(p);
          }
        },
      },
    );
  }

  const error = ai.error;
  return (
    <Card data-testid="ai-assistant">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Sparkles aria-hidden className="size-4" /> Describe your strategy
        </CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <form
          className="flex flex-col gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            submit();
          }}
        >
          <label htmlFor={`${id}-text`} className="sr-only">
            Strategy description
          </label>
          <Textarea
            id={`${id}-text`}
            value={text}
            maxLength={4000}
            rows={3}
            placeholder={
              modifying
                ? reviewing
                  ? "Refine the proposal, e.g. “use a 2% stop-loss instead”"
                  : "Describe a change, e.g. “add a 2% stop-loss”"
                : "e.g. “Buy INFY when RSI(14) drops below 30 and sell when it rises above 60”"
            }
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
                e.preventDefault();
                submit();
              }
            }}
          />
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
            {base !== null && (
              <div role="radiogroup" aria-label="What to do" className="flex gap-3 text-sm">
                <label className="flex items-center gap-1.5">
                  <input type="radio" checked={!fresh} onChange={() => setFresh(false)} />
                  {reviewing ? "Refine the proposal" : "Change this strategy"}
                </label>
                <label className="flex items-center gap-1.5">
                  <input type="radio" checked={fresh} onChange={() => setFresh(true)} />
                  Start over
                </label>
              </div>
            )}
            <Button
              type="submit"
              className="ml-auto"
              disabled={ai.isPending || text.trim().length < 3}
            >
              {ai.isPending ? (
                <>
                  <Loader2 aria-hidden className="animate-spin" /> Writing…
                </>
              ) : (
                <>
                  <Sparkles aria-hidden /> {modifying ? "Propose change" : "Propose strategy"}
                </>
              )}
            </Button>
          </div>
        </form>

        {base === null && !text && (
          <div className="flex flex-col gap-1 text-xs">
            <span className="text-muted-foreground">Try:</span>
            {EXAMPLES.map((ex) => (
              <button
                key={ex}
                type="button"
                className="text-muted-foreground hover:text-foreground text-left hover:underline"
                onClick={() => setText(ex)}
              >
                {ex}
              </button>
            ))}
          </div>
        )}

        <p className="text-muted-foreground text-xs" aria-live="polite">
          {ai.isPending
            ? "This can take up to a minute. You'll review the result before anything changes."
            : "You review every proposal before it replaces anything. Nothing runs automatically."}
        </p>

        {error && (
          <div role="alert" className="text-destructive flex flex-col gap-1 text-sm">
            <p>{error.message}</p>
            {error instanceof ApiError && error.problems.length > 0 && (
              <ul className="list-disc pl-5 text-xs">
                {error.problems.slice(0, 5).map((p, i) => (
                  <li key={i}>
                    <code>{p.location || "(spec)"}</code> {p.message}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
        {declined && (
          <div role="status" className="bg-muted flex flex-col gap-1 rounded-md p-3 text-sm">
            <p className="font-medium">This can’t be built as a strategy here.</p>
            {declined.explanation && <p>{declined.explanation}</p>}
            {declined.unsupported.length > 0 && (
              <ul className="list-disc pl-5 text-xs">
                {declined.unsupported.map((u, i) => (
                  <li key={i}>{u}</li>
                ))}
              </ul>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
