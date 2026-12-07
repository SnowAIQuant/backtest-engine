import type { Metadata } from "next";

import { BacktestsTable } from "@/components/backtests/backtests-table";
import { LinkButton } from "@/components/link-button";
import { PageHeader } from "@/components/page-header";

export const metadata: Metadata = { title: "Backtests" };

export default function BacktestsPage() {
  return (
    <>
      <PageHeader
        title="Backtests"
        description="Statuses update live while runs are queued or running."
      />
      <BacktestsTable
        empty={
          <div className="text-muted-foreground flex flex-col items-start gap-3 text-sm">
            No backtests yet. Open a strategy and press “Run backtest”.
            <LinkButton href="/strategies" variant="outline">
              Go to strategies
            </LinkButton>
          </div>
        }
      />
    </>
  );
}
