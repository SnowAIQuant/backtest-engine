"use client";

import { useQueryClient } from "@tanstack/react-query";
import {
  BookOpen,
  CandlestickChart,
  FlaskConical,
  LineChart,
  LogOut,
  Menu,
  Settings,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { use, useEffect, useState } from "react";
import { browser } from "react-dom";

import { KiteGate } from "@/components/kite/kite-gate";
import { ThemeToggle } from "@/components/theme-toggle";
import { Button } from "@/components/ui/button";
import { clearSession, getEmail, useToken } from "@/lib/auth";
import { cn } from "@/lib/utils";

const NAV = [
  { href: "/stocks", label: "Stocks", icon: CandlestickChart },
  { href: "/strategies", label: "Strategies", icon: FlaskConical },
  { href: "/backtests", label: "Backtests", icon: LineChart },
  { href: "/learn", label: "Learn", icon: BookOpen },
  { href: "/settings", label: "Settings", icon: Settings },
] as const;

function NavLinks({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  return (
    <nav className="flex flex-col gap-1" aria-label="Main">
      {NAV.map(({ href, label, icon: Icon }) => {
        const active = pathname === href || pathname.startsWith(`${href}/`);
        return (
          <Link
            key={href}
            href={href}
            onClick={onNavigate}
            aria-current={active ? "page" : undefined}
            className={cn(
              "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
              active
                ? "bg-sidebar-accent text-sidebar-accent-foreground"
                : "text-muted-foreground hover:bg-sidebar-accent/60 hover:text-foreground",
            )}
          >
            <Icon className="size-4" aria-hidden />
            {label}
          </Link>
        );
      })}
    </nav>
  );
}

function SidebarFooter() {
  const router = useRouter();
  const client = useQueryClient();
  const email = getEmail();
  return (
    <div className="flex flex-col gap-3 border-t pt-4">
      <ThemeToggle />
      <div className="flex items-center justify-between gap-2">
        <span className="text-muted-foreground truncate text-xs" title={email ?? undefined}>
          {email}
        </span>
        <Button
          variant="ghost"
          size="icon-sm"
          title="Sign out"
          onClick={() => {
            clearSession();
            client.clear();
            router.replace("/login");
          }}
        >
          <LogOut aria-hidden />
          <span className="sr-only">Sign out</span>
        </Button>
      </div>
    </div>
  );
}

function Brand() {
  return (
    <Link href="/stocks" className="flex items-center gap-2 px-3 font-semibold">
      <CandlestickChart className="size-5" aria-hidden />
      Backtesting Engine
    </Link>
  );
}

/** Signed-in layout. Renders only in the browser: the session token lives in localStorage. */
export function AppShell({ children }: { children: React.ReactNode }) {
  use(browser("The session token is stored in localStorage."));
  const token = useToken();
  const router = useRouter();
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (!token) router.replace("/login");
  }, [token, router]);

  if (!token) return null;

  return (
    <div className="flex min-h-screen flex-1">
      <aside className="bg-sidebar sticky top-0 hidden h-screen w-60 shrink-0 flex-col gap-6 border-r p-4 md:flex">
        <Brand />
        <div className="flex-1">
          <NavLinks />
        </div>
        <SidebarFooter />
      </aside>

      {/* mobile drawer */}
      {open && (
        <div className="fixed inset-0 z-40 md:hidden" role="dialog" aria-modal aria-label="Menu">
          <button
            type="button"
            className="absolute inset-0 bg-black/40"
            aria-label="Close menu"
            onClick={() => setOpen(false)}
          />
          <aside className="bg-sidebar relative flex h-full w-64 flex-col gap-6 border-r p-4">
            <div className="flex items-center justify-between">
              <Brand />
              <Button variant="ghost" size="icon-sm" onClick={() => setOpen(false)}>
                <X aria-hidden />
                <span className="sr-only">Close menu</span>
              </Button>
            </div>
            <div className="flex-1">
              <NavLinks onNavigate={() => setOpen(false)} />
            </div>
            <SidebarFooter />
          </aside>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="bg-background/95 sticky top-0 z-30 flex h-14 items-center gap-2 border-b px-4 backdrop-blur md:hidden">
          <Button variant="ghost" size="icon-sm" onClick={() => setOpen(true)}>
            <Menu aria-hidden />
            <span className="sr-only">Open menu</span>
          </Button>
          <Brand />
        </header>
        <main className="mx-auto w-full max-w-7xl flex-1 p-4 md:p-8">
          <KiteGate>{children}</KiteGate>
        </main>
      </div>
    </div>
  );
}

export function ShellFallback() {
  return (
    <div className="text-muted-foreground flex flex-1 items-center justify-center text-sm">
      Loading…
    </div>
  );
}
