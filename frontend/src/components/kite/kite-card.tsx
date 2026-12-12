"use client";

import { ConnectKite } from "@/components/kite/connect-button";
import { ErrorNote } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { dateTime } from "@/lib/format";
import { useDisconnectKite, useKiteStatus, useRemoveKite } from "@/lib/queries";

export function KiteCard() {
  const { data: kite, error } = useKiteStatus();
  const disconnect = useDisconnectKite();
  const remove = useRemoveKite();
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
        {kite && !kite.connected && <ConnectKite hasKeys={kite.has_keys} />}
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
        {kite?.has_keys && (
          <div className="flex flex-wrap items-center justify-between gap-2 border-t pt-4">
            <span className="text-muted-foreground max-w-sm">
              Removing Kite deletes your saved keys
              {kite.kite_user && ` and frees ${kite.kite_user} to be used with another email`}. Your
              strategies and backtests stay.
            </span>
            <Button
              variant="outline"
              size="sm"
              disabled={remove.isPending}
              onClick={() => {
                if (window.confirm("Remove Kite from this account?")) remove.mutate();
              }}
            >
              Remove Kite
            </Button>
          </div>
        )}
        {(disconnect.error ?? remove.error) && (
          <ErrorNote error={disconnect.error ?? remove.error} />
        )}
      </CardContent>
    </Card>
  );
}
