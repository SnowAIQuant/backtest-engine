"use client";

import { ConnectKiteButton, KiteNotSetUp } from "@/components/kite/connect-button";
import { ErrorNote } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { dateTime } from "@/lib/format";
import { useDisconnectKite, useKiteStatus } from "@/lib/queries";

export function KiteCard() {
  const { data: kite, error } = useKiteStatus();
  const disconnect = useDisconnectKite();
  return (
    <Card>
      <CardHeader>
        <CardTitle>Zerodha Kite</CardTitle>
        <CardDescription>
          Where all stocks and prices come from. This app never places orders.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4 text-sm">
        {error && <ErrorNote error={error} />}
        {kite && !kite.configured && <KiteNotSetUp />}
        {kite?.configured && !kite.connected && <ConnectKiteButton />}
        {kite?.connected && (
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span>
              Connected as <strong>{kite.kite_user}</strong> until {dateTime(kite.expires_at)}
            </span>
            <Button
              variant="outline"
              size="sm"
              disabled={disconnect.isPending}
              onClick={() => disconnect.mutate()}
            >
              Disconnect
            </Button>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
