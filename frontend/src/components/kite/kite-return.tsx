"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef } from "react";

import { takeReturnPath } from "@/components/kite/connect-button";
import { LinkButton } from "@/components/link-button";
import { ErrorNote, PageHeader } from "@/components/page-header";
import { useConnectKite } from "@/lib/queries";

/** Where Kite sends the browser after its login page. Swaps the one-time token, then goes back. */
export function KiteReturn() {
  const params = useSearchParams();
  const router = useRouter();
  const { mutate, error } = useConnectKite();
  const sent = useRef(false); // the token works once; effects can run twice in development
  const token = params.get("request_token");
  const state = params.get("state");

  useEffect(() => {
    if (!token || !state || sent.current) return;
    sent.current = true;
    mutate({ request_token: token, state }, { onSuccess: () => router.replace(takeReturnPath()) });
  }, [token, state, mutate, router]);

  const problem = error ?? (token && state ? null : new Error("The Kite login wasn't completed."));
  return (
    <>
      <PageHeader title="Connecting Kite" />
      {problem ? (
        <div className="flex flex-col items-start gap-4">
          <ErrorNote error={problem} />
          <LinkButton href="/stocks" variant="outline">
            Try again
          </LinkButton>
        </div>
      ) : (
        <p className="text-muted-foreground text-sm">Finishing your Kite login…</p>
      )}
    </>
  );
}
