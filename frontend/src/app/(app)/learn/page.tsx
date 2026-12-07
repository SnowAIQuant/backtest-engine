import { BookOpen } from "lucide-react";
import type { Metadata } from "next";

import { PageHeader } from "@/components/page-header";
import { Card, CardContent } from "@/components/ui/card";

export const metadata: Metadata = { title: "Learn" };

export default function LearnPage() {
  return (
    <>
      <PageHeader
        title="Learn"
        description="Guides to indicators, metrics and backtesting pitfalls."
      />
      <Card>
        <CardContent className="flex flex-col items-center gap-3 py-12 text-center">
          <BookOpen className="text-muted-foreground size-8" aria-hidden />
          <p className="font-medium">Coming soon</p>
          <p className="text-muted-foreground max-w-md text-sm">
            Explanations of every indicator, what each metric means, and how to avoid over-fitting
            and look-ahead bias.
          </p>
        </CardContent>
      </Card>
    </>
  );
}
