"use client";

import { usePathname } from "next/navigation";
import { useState } from "react";

import { ConnectKite, ConnectKiteButton } from "@/components/kite/connect-button";
import { ErrorNote } from "@/components/page-header";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useKiteStatus } from "@/lib/queries";

const OPEN_PAGES = ["/settings", "/learn"]; // includes /settings/kite, where Kite sends us back

/**
 * All prices come from Kite, so the app asks for that login first. If the login ends while a
 * page is open, the page stays (it may hold unsaved work) under a notice.
 */
export function KiteGate({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { data: kite, error } = useKiteStatus();
  const [passed, setPassed] = useState(false);
  if (kite?.connected && !passed) setPassed(true);

  const open = OPEN_PAGES.some((p) => pathname === p || pathname.startsWith(`${p}/`));
  // one branch for both, with the notice as an optional sibling: React then keeps the page
  if (open || kite?.connected || passed)
    return (
      <>
        {!open && !kite?.connected && (
          <div
            role="status"
            className="bg-muted mb-6 flex flex-wrap items-center justify-between gap-3 rounded-lg border px-4 py-3 text-sm"
          >
            Your Kite login has ended. Connect again to get prices and run backtests.
            <ConnectKiteButton newTab />
          </div>
        )}
        {children}
      </>
    );
  if (error) return <ErrorNote error={error} />;
  if (!kite) return <p className="text-muted-foreground text-sm">Loading…</p>;
  return (
    <Card className="mx-auto mt-10 max-w-lg">
      <CardHeader>
        <CardTitle>Connect your Zerodha Kite account</CardTitle>
        <CardDescription>
          Stocks and prices come from your own Kite account, so connect it to start. You log in on
          Zerodha&apos;s own page. A Kite account can be linked to one email only. This app only
          reads market data and never places orders.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <ConnectKite hasKeys={kite.has_keys} />
        <p className="text-muted-foreground text-xs">
          Zerodha ends every login around 6 AM, so you&apos;ll be asked once a day.
        </p>
      </CardContent>
    </Card>
  );
}
