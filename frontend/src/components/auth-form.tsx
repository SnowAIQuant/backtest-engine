"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, call } from "@/lib/api/client";
import { setSession } from "@/lib/auth";

export function AuthForm({ mode }: { mode: "login" | "signup" }) {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const signup = mode === "signup";

  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const body = { email: String(form.get("email")), password: String(form.get("password")) };
    setPending(true);
    setError(null);
    try {
      const out = await call(
        signup ? api.POST("/auth/signup", { body }) : api.POST("/auth/login", { body }),
      );
      setSession(out.access_token, out.user.email);
      router.replace("/stocks");
    } catch (e) {
      setError(e instanceof Error ? e.message : "something went wrong");
      setPending(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>{signup ? "Create an account" : "Sign in"}</CardTitle>
        <CardDescription>
          {signup ? "Email and a password of at least 8 characters." : "Welcome back."}
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={onSubmit} className="flex flex-col gap-4">
          <div className="flex flex-col gap-2">
            <Label htmlFor="email">Email</Label>
            <Input id="email" name="email" type="email" autoComplete="email" required />
          </div>
          <div className="flex flex-col gap-2">
            <Label htmlFor="password">Password</Label>
            <Input
              id="password"
              name="password"
              type="password"
              autoComplete={signup ? "new-password" : "current-password"}
              minLength={8}
              maxLength={72}
              required
            />
          </div>
          {error && (
            <Alert variant="destructive">
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          )}
          <Button type="submit" disabled={pending}>
            {pending ? "Please wait…" : signup ? "Sign up" : "Sign in"}
          </Button>
          <p className="text-muted-foreground text-center text-sm">
            {signup ? "Already have an account? " : "New here? "}
            <Link href={signup ? "/login" : "/signup"} className="text-foreground underline">
              {signup ? "Sign in" : "Create an account"}
            </Link>
          </p>
          {!signup && (
            <details className="text-muted-foreground text-sm">
              <summary className="cursor-pointer text-center">Forgot your password?</summary>
              <p className="mt-2">On the computer running the app, in its folder, run:</p>
              <code className="bg-muted mt-1 block rounded p-2 text-xs break-words">
                docker compose exec api python -m app.reset_password --email you@example.com
              </code>
            </details>
          )}
        </form>
      </CardContent>
    </Card>
  );
}
