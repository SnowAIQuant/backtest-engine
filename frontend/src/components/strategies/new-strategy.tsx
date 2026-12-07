"use client";

import { useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, FileUp } from "lucide-react";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";

import { StrategyBuilder } from "@/components/builder/strategy-builder";
import { TemplatesGallery } from "@/components/builder/templates-gallery";
import { PageHeader } from "@/components/page-header";
import { RunCard } from "@/components/strategies/run-card";
import { Button } from "@/components/ui/button";
import { api, call } from "@/lib/api/client";
import type { JsonObject } from "@/lib/spec/path";
import { keys } from "@/lib/queries";

export function NewStrategy() {
  const router = useRouter();
  const client = useQueryClient();
  const [spec, setSpec] = useState<JsonObject | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  async function create(next: JsonObject, then: "open" | "stay") {
    const created = await call(api.POST("/strategies", { body: { spec: next } }));
    await client.invalidateQueries({ queryKey: keys.strategies });
    if (then === "open") router.push(`/strategies/${created.id}`);
    return created;
  }

  async function onFile(file: File | undefined) {
    if (!file) return;
    try {
      const v: unknown = JSON.parse(await file.text());
      if (!v || typeof v !== "object" || Array.isArray(v))
        throw new Error("the spec must be a JSON object");
      setUploadError(null);
      setSpec(v as JsonObject);
    } catch (e) {
      setUploadError(`Can’t read ${file.name}: ${(e as Error).message}`);
    }
    if (fileRef.current) fileRef.current.value = "";
  }

  if (!spec) {
    return (
      <>
        <PageHeader
          title="New strategy"
          description="Start from a template or a blank strategy, then edit it in the builder. You can also upload a spec, or paste one in the JSON tab."
          actions={
            <>
              <Button variant="outline" onClick={() => fileRef.current?.click()}>
                <FileUp aria-hidden /> Upload .json
              </Button>
              <input
                ref={fileRef}
                type="file"
                accept="application/json,.json"
                className="hidden"
                onChange={(e) => void onFile(e.target.files?.[0])}
              />
            </>
          }
        />
        {uploadError && (
          <p className="text-destructive mb-4 text-sm" role="alert">
            {uploadError}
          </p>
        )}
        <h2 className="mb-3 text-sm font-medium">Templates</h2>
        <TemplatesGallery onPick={setSpec} />
      </>
    );
  }

  return (
    <>
      <PageHeader
        title="New strategy"
        description="Changes are checked as you edit. Saving creates version 1."
        actions={
          <Button variant="outline" onClick={() => setSpec(null)}>
            <ArrowLeft aria-hidden /> Templates
          </Button>
        }
      />
      <StrategyBuilder
        initial={spec}
        saveLabel="Create strategy"
        onSave={(next) => create(next, "open")}
        side={({ spec: draft, valid, dirty }) => (
          <RunCard
            strategyId={null}
            dirty={dirty}
            valid={valid}
            save={() => create(draft, "stay")} // stay: RunCard opens the run
          />
        )}
      />
    </>
  );
}
