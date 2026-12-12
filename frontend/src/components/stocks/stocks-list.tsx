"use client";

import { Search } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { NativeSelect } from "@/components/native-select";
import { ErrorNote, PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useDebounced } from "@/hooks/use-debounced";
import { useStocks } from "@/lib/queries";
import { stockHref } from "@/lib/stocks";

const PAGE = 50;

export function StocksList() {
  const [q, setQ] = useState("");
  const [segment, setSegment] = useState<"" | "EQ" | "INDEX">("");
  const [page, setPage] = useState(0);
  const { data, error, isPending } = useStocks({
    q: useDebounced(q.trim(), 250),
    segment: segment || undefined,
    limit: PAGE,
    offset: page * PAGE,
  });
  const first = page * PAGE + 1;
  return (
    <>
      <PageHeader title="Stocks" description="Every stock, ETF and index on NSE, from Kite." />
      <div className="mb-4 flex flex-wrap gap-3">
        <div className="relative w-full max-w-sm">
          <Search aria-hidden className="text-muted-foreground absolute top-2 left-2.5 size-4" />
          <Input
            aria-label="Search stocks"
            className="pl-8"
            placeholder="Search by symbol or name"
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setPage(0);
            }}
          />
        </div>
        <NativeSelect
          aria-label="Type"
          value={segment}
          onChange={(e) => {
            setSegment(e.target.value as typeof segment);
            setPage(0);
          }}
        >
          <option value="">Stocks and indices</option>
          <option value="EQ">Stocks and ETFs</option>
          <option value="INDEX">Indices</option>
        </NativeSelect>
      </div>
      {error && <ErrorNote error={error} />}
      {isPending && <Skeleton className="h-96 w-full" />}
      {data && data.total === 0 && (
        <p className="text-muted-foreground text-sm">Nothing on Kite matches.</p>
      )}
      {data && data.total > 0 && (
        <>
          <ul className="divide-y rounded-xl border" aria-label="Stocks">
            {data.items.map((s) => (
              <li key={s.key}>
                <Link
                  href={stockHref(s.symbol)}
                  className="hover:bg-muted flex items-center gap-3 px-4 py-2.5 text-sm"
                >
                  <span className="w-40 shrink-0 truncate font-medium">{s.symbol}</span>
                  <span className="text-muted-foreground min-w-0 flex-1 truncate">{s.name}</span>
                  {s.segment === "INDEX" && (
                    <span className="text-muted-foreground text-xs">Index</span>
                  )}
                </Link>
              </li>
            ))}
          </ul>
          <div className="text-muted-foreground mt-3 flex items-center justify-between gap-3 text-sm">
            <span className="tabular">
              {first}–{first + data.items.length - 1} of {data.total.toLocaleString("en-IN")}
            </span>
            <div className="flex gap-2">
              <Button
                variant="outline"
                size="sm"
                disabled={page === 0}
                onClick={() => setPage(page - 1)}
              >
                Previous
              </Button>
              <Button
                variant="outline"
                size="sm"
                disabled={(page + 1) * PAGE >= data.total}
                onClick={() => setPage(page + 1)}
              >
                Next
              </Button>
            </div>
          </div>
        </>
      )}
    </>
  );
}
