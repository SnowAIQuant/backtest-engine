"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";

import { ErrorNote } from "@/components/page-header";
import { StatusBadge } from "@/components/status-badge";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { date, dateTime, num, pct } from "@/lib/format";
import { useBacktests } from "@/lib/queries";
import { cn } from "@/lib/utils";

function Signed({ value, digits = 1 }: { value: number | null | undefined; digits?: number }) {
  const cls =
    value === null || value === undefined || value === 0
      ? ""
      : value > 0
        ? "text-[var(--viz-gain-text)]"
        : "text-[var(--viz-loss-text)]";
  return <span className={cn("tabular", cls)}>{pct(value, digits, true)}</span>;
}

export function BacktestsTable({
  strategyId,
  empty,
}: {
  strategyId?: number;
  empty?: React.ReactNode;
}) {
  const router = useRouter();
  const { data, error, isPending } = useBacktests(strategyId);
  if (error) return <ErrorNote error={error} />;
  if (isPending) return <Skeleton className="h-40" />;
  if (data.length === 0)
    return <>{empty ?? <p className="text-muted-foreground text-sm">No backtests yet.</p>}</>;
  return (
    <div className="overflow-x-auto rounded-lg border">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Strategy</TableHead>
            <TableHead>Period</TableHead>
            <TableHead>Status</TableHead>
            <TableHead className="text-right">Return</TableHead>
            <TableHead className="text-right">Sharpe</TableHead>
            <TableHead className="text-right">Max DD</TableHead>
            <TableHead className="text-right">Trades</TableHead>
            <TableHead>Started</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {data.map((run) => (
            <TableRow
              key={run.id}
              className="cursor-pointer"
              onClick={() => router.push(`/backtests/${run.id}`)}
            >
              <TableCell className="font-medium">
                <Link href={`/backtests/${run.id}`} onClick={(e) => e.stopPropagation()}>
                  {run.strategy_name}
                </Link>{" "}
                <span className="text-muted-foreground text-xs">
                  v{run.version} · {run.timeframe}
                </span>
              </TableCell>
              <TableCell className="text-muted-foreground text-xs whitespace-nowrap">
                {date(run.start_date)} – {date(run.end_date)}
              </TableCell>
              <TableCell>
                <StatusBadge run={run} />
              </TableCell>
              <TableCell className="text-right">
                <Signed value={run.summary?.total_return} />
              </TableCell>
              <TableCell className="tabular text-right">{num(run.summary?.sharpe)}</TableCell>
              <TableCell className="tabular text-right">
                {pct(run.summary?.max_drawdown_pct, 1)}
              </TableCell>
              <TableCell className="tabular text-right">{run.summary?.trades ?? "—"}</TableCell>
              <TableCell className="text-muted-foreground text-xs whitespace-nowrap">
                {dateTime(run.created_at)}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
