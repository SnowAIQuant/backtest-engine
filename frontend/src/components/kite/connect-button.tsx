"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { ErrorNote } from "@/components/page-header";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useKiteLogin, useSaveKiteKeys } from "@/lib/queries";

const RETURN_KEY = "kite-return-to";

/** Where to go after Kite's login page: where the user was, if it's a page of this app. */
export function takeReturnPath(): string {
  const path = sessionStorage.getItem(RETURN_KEY);
  sessionStorage.removeItem(RETURN_KEY);
  return path?.startsWith("/") && !path.startsWith("//") ? path : "/stocks";
}

/** Remembers this page and goes to Kite's login page. */
function useGoToKite() {
  const login = useKiteLogin();
  const go = async (tab: Window | null = null) => {
    const { pathname, search } = window.location;
    sessionStorage.setItem(RETURN_KEY, pathname + search);
    // Awaited, not mutate() callbacks: saving the keys swaps the form for the button, and React
    // Query skips the callbacks of a component that is gone.
    try {
      const { url } = await login.mutateAsync();
      (tab ?? window).location.assign(url);
    } catch {
      tab?.close(); // the message is in login.error
    }
  };
  return { go, login };
}

/** For a user with saved keys; `newTab` keeps this page (and any unsaved work) open. */
export function ConnectKiteButton({ newTab = false }: { newTab?: boolean }) {
  const { go, login } = useGoToKite();
  return (
    <div className="flex flex-col items-start gap-2">
      <Button
        size={newTab ? "sm" : "default"}
        disabled={login.isPending}
        // the tab must be opened during the click, before the address is known
        onClick={() => void go(newTab ? window.open("", "_blank") : null)}
      >
        Connect Kite
      </Button>
      {login.error && <ErrorNote error={login.error} />}
    </div>
  );
}

/** Saves the user's own Kite keys, then goes to Kite's login page. */
export function KiteKeysForm() {
  const save = useSaveKiteKeys();
  const { go, login } = useGoToKite();
  return (
    <form
      className="flex flex-col gap-4 text-sm"
      onSubmit={(e) => {
        e.preventDefault();
        const form = new FormData(e.currentTarget);
        save.mutate(
          {
            api_key: String(form.get("api_key")).trim(),
            api_secret: String(form.get("api_secret")).trim(),
          },
          { onSuccess: () => void go() },
        );
      }}
    >
      <ol className="text-muted-foreground list-decimal space-y-1 pl-5">
        <li>
          Create an app at{" "}
          <a
            href="https://developers.kite.trade"
            target="_blank"
            rel="noreferrer"
            className="text-foreground underline"
          >
            developers.kite.trade
          </a>
          , on the paid Connect plan (the free one has no prices).
        </li>
        <li>
          Set its redirect URL to{" "}
          <code className="text-foreground break-all">{window.location.origin}/settings/kite</code>
        </li>
        <li>Copy its API key and secret here.</li>
      </ol>
      <div className="flex flex-col gap-2">
        <Label htmlFor="api_key">API key</Label>
        <Input id="api_key" name="api_key" autoComplete="off" required />
      </div>
      <div className="flex flex-col gap-2">
        <Label htmlFor="api_secret">API secret</Label>
        <Input
          id="api_secret"
          name="api_secret"
          type="password"
          autoComplete="off"
          minLength={6}
          required
        />
      </div>
      <Button type="submit" className="self-start" disabled={save.isPending || login.isPending}>
        Save and connect
      </Button>
      {(save.error ?? login.error) && <ErrorNote error={save.error ?? login.error} />}
    </form>
  );
}

/** The whole connect step: the keys once, then just a button. */
export function ConnectKite({ hasKeys }: { hasKeys: boolean }) {
  const [changing, setChanging] = useState(false);
  if (!hasKeys || changing) return <KiteKeysForm />;
  return (
    <div className="flex flex-col items-start gap-3">
      <ConnectKiteButton />
      <Button variant="link" size="sm" className="px-0" onClick={() => setChanging(true)}>
        Use different Kite keys
      </Button>
    </div>
  );
}
