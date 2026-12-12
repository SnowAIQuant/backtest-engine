"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";

import { KiteCard } from "@/components/kite/kite-card";
import { PageHeader } from "@/components/page-header";
import { ThemeToggle } from "@/components/theme-toggle";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { API_URL } from "@/lib/api/client";
import { clearSession } from "@/lib/auth";
import { dateTime } from "@/lib/format";
import { useMe } from "@/lib/queries";

export function SettingsView() {
  const me = useMe();
  const router = useRouter();
  const client = useQueryClient();
  return (
    <>
      <PageHeader title="Settings" />
      <div className="grid max-w-2xl gap-6">
        <Card>
          <CardHeader>
            <CardTitle>Appearance</CardTitle>
            <CardDescription>Light, dark, or follow the system setting.</CardDescription>
          </CardHeader>
          <CardContent>
            <ThemeToggle />
          </CardContent>
        </Card>
        <KiteCard />
        <Card>
          <CardHeader>
            <CardTitle>Account</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-3 text-sm">
            <div>
              <span className="text-muted-foreground">Email: </span>
              {me.data?.email ?? "…"}
            </div>
            <div>
              <span className="text-muted-foreground">Member since: </span>
              {dateTime(me.data?.created_at)}
            </div>
            <div>
              <span className="text-muted-foreground">API: </span>
              <code>{API_URL}</code>
            </div>
            <Button
              variant="outline"
              className="self-start"
              onClick={() => {
                clearSession();
                client.clear();
                router.replace("/login");
              }}
            >
              Sign out
            </Button>
          </CardContent>
        </Card>
      </div>
    </>
  );
}
