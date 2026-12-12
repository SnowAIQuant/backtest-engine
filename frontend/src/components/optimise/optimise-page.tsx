"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";

import { OptimiseForm } from "@/components/optimise/optimise-form";
import { ErrorNote, PageHeader } from "@/components/page-header";
import { LinkButton } from "@/components/link-button";
import { StatusBadge } from "@/components/status-badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { dateTime } from "@/lib/format";
import { useOptimisations, useStrategy } from "@/lib/queries";
import type { JsonObject } from "@/lib/spec/path";

export function OptimisePage() {
  const params = useParams<{ id: string }>();
  const id = Number(params.id);
  const router = useRouter();
  const strategy = useStrategy(id);
  const past = useOptimisations(id);
  if (strategy.error) return <ErrorNote error={strategy.error} />;
  if (!strategy.data) return <Skeleton className="h-96" />;
  const s = strategy.data;
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title={`Optimise: ${s.name}`}
        description="Search parameter values, check that the winner is robust, and keep unseen data back for a final test."
        actions={
          <LinkButton variant="outline" href={`/strategies/${id}`}>
            Back to strategy
          </LinkButton>
        }
      />
      <OptimiseForm
        key={s.latest_version}
        strategyId={id}
        version={s.latest_version}
        spec={s.spec as JsonObject}
        onStarted={(o) => router.push(`/optimisations/${o}`)}
      />
      {!!past.data?.length && (
        <Card>
          <CardHeader>
            <CardTitle>Earlier optimisations</CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="divide-y text-sm">
              {past.data.map((o) => (
                <li key={o.id} className="flex flex-wrap items-center gap-3 py-2">
                  <Link className="font-medium underline" href={`/optimisations/${o.id}`}>
                    #{o.id} {o.kind === "walk_forward" ? "Walk-forward" : "Grid search"}
                  </Link>
                  <span className="text-muted-foreground">
                    v{o.version} · {o.trials_total} backtests · {dateTime(o.created_at)}
                    {o.holdout.status === "revealed" && " · holdout revealed"}
                  </span>
                  <StatusBadge run={o} />
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
