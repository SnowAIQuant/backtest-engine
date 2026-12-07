"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";

import { PageHeader } from "@/components/page-header";
import { SpecEditor } from "@/components/strategies/spec-editor";
import { Card, CardContent } from "@/components/ui/card";
import { api, call } from "@/lib/api/client";
import { keys } from "@/lib/queries";

export function NewStrategy() {
  const router = useRouter();
  const client = useQueryClient();
  return (
    <>
      <PageHeader
        title="New strategy"
        description="Paste or upload a strategy spec as JSON. It is validated against the schema, the compiler rules and the available market data."
      />
      <Card>
        <CardContent>
          <SpecEditor
            submitLabel="Create strategy"
            onSubmit={async (spec) => {
              const created = await call(api.POST("/strategies", { body: { spec } }));
              await client.invalidateQueries({ queryKey: keys.strategies });
              router.push(`/strategies/${created.id}`);
            }}
          />
        </CardContent>
      </Card>
    </>
  );
}
