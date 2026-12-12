"use client";

import { Button } from "@/components/ui/button";
import { ErrorNote } from "@/components/page-header";
import { useKiteLogin } from "@/lib/queries";

const RETURN_KEY = "kite-return-to";

/** Where to go after Kite's login page: where the user was, if it's a page of this app. */
export function takeReturnPath(): string {
  const path = sessionStorage.getItem(RETURN_KEY);
  sessionStorage.removeItem(RETURN_KEY);
  return path?.startsWith("/") && !path.startsWith("//") ? path : "/stocks";
}

/** Goes to Kite's login page; `newTab` keeps this page (and any unsaved work) open. */
export function ConnectKiteButton({ newTab = false }: { newTab?: boolean }) {
  const login = useKiteLogin();
  return (
    <div className="flex flex-col items-start gap-2">
      <Button
        size={newTab ? "sm" : "default"}
        disabled={login.isPending}
        onClick={() => {
          const { pathname, search } = window.location;
          sessionStorage.setItem(RETURN_KEY, pathname + search);
          const tab = newTab ? window.open("", "_blank") : null; // must open during the click
          login.mutate(undefined, {
            onSuccess: ({ url }) => (tab ?? window).location.assign(url),
            onError: () => tab?.close(),
          });
        }}
      >
        Connect Kite
      </Button>
      {login.error && <ErrorNote error={login.error} />}
    </div>
  );
}

export function KiteNotSetUp() {
  return (
    <p className="text-muted-foreground text-sm">
      Kite isn&apos;t set up on this server yet: add <code>KITE_API_KEY</code> and{" "}
      <code>KITE_API_SECRET</code> to <code>.env</code> and restart.
    </p>
  );
}
