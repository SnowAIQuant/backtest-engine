"use client";

import { FlaskConical, Plus } from "lucide-react";
import Link from "next/link";

import { LinkButton } from "@/components/link-button";
import { ErrorNote, PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { dateTime } from "@/lib/format";
import { useStrategies } from "@/lib/queries";

export function StrategiesList() {
  const { data, error, isPending } = useStrategies();
  return (
    <>
      <PageHeader
        title="Strategies"
        description="Every save creates a new version; backtests run a specific version."
        actions={
          <LinkButton href="/strategies/new">
            <Plus aria-hidden /> New strategy
          </LinkButton>
        }
      />
      {error && <ErrorNote error={error} />}
      {isPending && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-32" />
          ))}
        </div>
      )}
      {data && data.length === 0 && (
        <Card>
          <CardContent className="flex flex-col items-center gap-3 py-12 text-center">
            <FlaskConical className="text-muted-foreground size-8" aria-hidden />
            <p className="font-medium">No strategies yet</p>
            <p className="text-muted-foreground max-w-sm text-sm">
              Paste or upload a strategy spec (JSON) to create your first one. The rule builder
              comes later.
            </p>
            <LinkButton href="/strategies/new">
              <Plus aria-hidden /> New strategy
            </LinkButton>
          </CardContent>
        </Card>
      )}
      {data && data.length > 0 && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {data.map((s) => (
            <Link key={s.id} href={`/strategies/${s.id}`} className="group">
              <Card className="group-hover:ring-foreground/20 h-full transition-shadow">
                <CardHeader>
                  <div className="flex items-start justify-between gap-2">
                    <CardTitle className="leading-snug">{s.name}</CardTitle>
                    <Badge variant="outline">v{s.latest_version}</Badge>
                  </div>
                  <CardDescription className="line-clamp-2">
                    {s.description || "No description"}
                  </CardDescription>
                </CardHeader>
                <CardContent className="text-muted-foreground text-xs">
                  Saved {dateTime(s.updated_at)}
                </CardContent>
              </Card>
            </Link>
          ))}
        </div>
      )}
    </>
  );
}
