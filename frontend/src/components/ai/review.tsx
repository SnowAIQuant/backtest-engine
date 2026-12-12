"use client";

import { Check, CircleHelp, Sparkles, TriangleAlert, X } from "lucide-react";
import { useEffect, useRef } from "react";

import { RuleBuilder } from "@/components/builder/rule-builder";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { AiProposal } from "@/lib/api/client";
import { findAt, jumpTo } from "@/lib/spec/dom";
import type { Indicator } from "@/lib/spec/model";
import type { JsonObject } from "@/lib/spec/path";
import { summaryChanges } from "@/lib/spec/summary";

const noop = () => {};

/**
 * An AI proposal under review: what it does, what it assumed (highlighted on the fields
 * below), what it couldn't express, and the proposed spec, read-only, in the rule builder.
 * Nothing changes until the user clicks Accept.
 */
export function AiReview({
  proposal,
  current,
  indicators,
  onAccept,
  onDiscard,
}: {
  proposal: AiProposal & { spec: JsonObject };
  /** The draft it would replace, to list what changes; null on a new strategy. */
  current: JsonObject | null;
  indicators: Indicator[];
  onAccept: () => void;
  onDiscard: () => void;
}) {
  const preview = useRef<HTMLFieldSetElement>(null);
  const changes = current ? summaryChanges(current, proposal.spec) : [];

  // mark the fields each assumption is about (numbered like the list)
  useEffect(() => {
    const root = preview.current;
    if (!root) return;
    const marked: HTMLElement[] = [];
    proposal.assumptions.forEach((a, i) => {
      if (!a.path.length) return;
      const el = findAt(root, a.path);
      if (!el) return;
      const prev = el.getAttribute("data-ai-assumption");
      el.setAttribute("data-ai-assumption", prev ? `${prev},${i + 1}` : String(i + 1));
      el.title = a.message;
      marked.push(el);
    });
    return () => {
      for (const el of marked) {
        el.removeAttribute("data-ai-assumption");
        el.removeAttribute("title");
      }
    };
  }, [proposal, indicators]);

  return (
    <div className="flex flex-col gap-4" data-testid="ai-review">
      <Card className="border-amber-500/60">
        <CardHeader>
          <CardTitle className="flex flex-wrap items-center gap-2">
            <Sparkles aria-hidden className="size-4" /> Proposed by AI
            <Badge variant="outline">Not applied yet</Badge>
          </CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-4 text-sm">
          {proposal.explanation && (
            <p className="whitespace-pre-line" data-testid="ai-explanation">
              {proposal.explanation}
            </p>
          )}

          {changes.length > 0 && (
            <section aria-label="Changes">
              <h3 className="mb-1 font-medium">Changes</h3>
              <dl className="flex flex-col gap-1.5">
                {changes.map((c) => (
                  <div key={c.label} className="grid grid-cols-[3.5rem_minmax(0,1fr)] gap-2">
                    <dt className="text-muted-foreground text-xs leading-5">{c.label}</dt>
                    <dd className="flex flex-col">
                      {c.before && (
                        <span className="text-muted-foreground line-through">{c.before}</span>
                      )}
                      {c.after ? <span>{c.after}</span> : <em>removed</em>}
                    </dd>
                  </div>
                ))}
              </dl>
            </section>
          )}
          {current && changes.length === 0 && (
            <p className="text-muted-foreground">No change to the rules’ summary.</p>
          )}

          {proposal.assumptions.length > 0 && (
            <section
              aria-label="Assumptions"
              className="rounded-md border border-amber-500/50 bg-amber-500/10 p-3"
            >
              <h3 className="mb-1 flex items-center gap-1.5 font-medium">
                <CircleHelp aria-hidden className="size-4 text-amber-600" /> Assumptions to check
              </h3>
              <ol className="flex list-decimal flex-col gap-1 pl-5">
                {proposal.assumptions.map((a, i) => (
                  <li key={i}>
                    {a.path.length ? (
                      <button
                        type="button"
                        className="text-left hover:underline"
                        onClick={() => jumpTo(preview.current, a.path)}
                      >
                        {a.message}{" "}
                        <code className="text-muted-foreground text-xs">{a.location}</code>
                      </button>
                    ) : (
                      a.message
                    )}
                  </li>
                ))}
              </ol>
            </section>
          )}

          {proposal.unsupported.length > 0 && (
            <section
              aria-label="Not included"
              className="border-destructive/40 bg-destructive/5 rounded-md border p-3"
            >
              <h3 className="text-destructive mb-1 flex items-center gap-1.5 font-medium">
                <TriangleAlert aria-hidden className="size-4" /> Couldn’t be expressed, so left out
              </h3>
              <ul className="flex list-disc flex-col gap-1 pl-5">
                {proposal.unsupported.map((u, i) => (
                  <li key={i}>{u}</li>
                ))}
              </ul>
            </section>
          )}

          {proposal.warnings.length > 0 && (
            <ul className="flex flex-col gap-1 text-xs text-amber-700 dark:text-amber-400">
              {proposal.warnings.map((w, i) => (
                <li key={i}>
                  <code>{w.location || "(spec)"}</code> {w.message}
                </li>
              ))}
            </ul>
          )}

          <div className="flex flex-wrap gap-2">
            <Button onClick={onAccept}>
              <Check aria-hidden /> Accept
            </Button>
            <Button variant="outline" onClick={onDiscard}>
              <X aria-hidden /> Discard
            </Button>
            <span className="text-muted-foreground self-center text-xs">
              Accepting replaces the {current ? "current draft" : "draft"}; you still save it
              yourself.
            </span>
          </div>
        </CardContent>
      </Card>

      <fieldset
        ref={preview}
        disabled
        aria-label="Proposed strategy (read-only)"
        className="min-w-0"
      >
        <RuleBuilder spec={proposal.spec} onChange={noop} indicators={indicators} problems={[]} />
      </fieldset>
    </div>
  );
}
