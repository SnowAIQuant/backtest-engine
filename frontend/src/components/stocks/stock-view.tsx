"use client";

import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { LinkButton } from "@/components/link-button";
import { ErrorNote, PageHeader } from "@/components/page-header";
import { StockChart } from "@/components/stocks/stock-chart";
import { Button } from "@/components/ui/button";
import type { Quote } from "@/lib/api/client";
import { dateTime, num, pct, tone } from "@/lib/format";
import { useQuote, useStock } from "@/lib/queries";
import { CHARTS, type Chart } from "@/lib/stocks";
import { cn } from "@/lib/utils";

function Price({ quote, currency }: { quote: Quote; currency: string }) {
  const before = quote.previous_close;
  const change = before ? quote.price - before : null;
  const t = tone(change);
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-x-8 gap-y-3">
      <div>
        <p className="tabular text-3xl font-semibold" data-testid="live-price">
          {currency}
          {quote.price.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
        </p>
        <p className="tabular text-sm">
          {change !== null && before && (
            <span
              className={cn(
                t === "gain" && "text-[var(--viz-gain-text)]",
                t === "loss" && "text-[var(--viz-loss-text)]",
              )}
            >
              {change > 0 ? "+" : ""}
              {num(change)} ({pct(change / before, 2, true)})
            </span>
          )}{" "}
          <span className="text-muted-foreground">
            {quote.market_open ? "Live" : `Market closed · last price ${dateTime(quote.time)}`}
          </span>
        </p>
      </div>
      <dl className="tabular flex flex-wrap gap-x-6 gap-y-2 text-sm">
        {(
          [
            ["Open", num(quote.open)],
            ["High", num(quote.high)],
            ["Low", num(quote.low)],
            ["Previous close", num(before)],
            ...(quote.volume === null ? [] : [["Volume", quote.volume.toLocaleString("en-IN")]]),
          ] as [string, string][]
        ).map(([label, value]) => (
          <div key={label}>
            <dt className="text-muted-foreground text-xs">{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

export function StockView() {
  const symbol = decodeURIComponent(useParams<{ symbol: string }>().symbol);
  const key = `NSE:${symbol}`;
  const stock = useStock(key);
  const quote = useQuote(key, stock.isSuccess);
  const [chart, setChart] = useState<Chart>(CHARTS[0]);

  return (
    <>
      <Link
        href="/stocks"
        className="text-muted-foreground hover:text-foreground mb-3 inline-flex items-center gap-1 text-sm"
      >
        <ArrowLeft aria-hidden className="size-4" /> Stocks
      </Link>
      <PageHeader
        title={symbol}
        description={stock.data?.name}
        actions={
          stock.data?.segment === "EQ" && (
            <LinkButton href={`/strategies/new?symbol=${encodeURIComponent(symbol)}`}>
              Create a strategy
            </LinkButton>
          )
        }
      />
      {stock.error ? (
        <ErrorNote error={stock.error} />
      ) : (
        <>
          {quote.error && !quote.data && (
            <div className="mb-4">
              <ErrorNote error={quote.error} />
            </div>
          )}
          {quote.data && (
            <Price quote={quote.data} currency={stock.data?.segment === "EQ" ? "₹" : ""} />
          )}
          <div className="mb-3 flex flex-wrap gap-1" role="group" aria-label="Chart interval">
            {CHARTS.map((c) => (
              <Button
                key={c.timeframe}
                size="sm"
                variant={c === chart ? "secondary" : "ghost"}
                aria-pressed={c === chart}
                onClick={() => setChart(c)}
              >
                {c.label}
              </Button>
            ))}
          </div>
          {stock.data && (
            <StockChart
              key={`${key} ${chart.timeframe}`}
              instrument={key}
              chart={chart}
              quote={quote.data}
            />
          )}
        </>
      )}
    </>
  );
}
