"use client";

import { useSyncExternalStore } from "react";

/**
 * The JWT lives in localStorage (simple; swap for an httpOnly cookie or a provider later).
 * Components subscribe with useToken() and re-render on sign-in / sign-out in any tab.
 */
const KEY = "bt.token";
const EMAIL_KEY = "bt.email";
const listeners = new Set<() => void>();

function emit() {
  listeners.forEach((l) => l());
}

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(KEY);
}

export function getEmail(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(EMAIL_KEY);
}

export function setSession(token: string, email: string) {
  window.localStorage.setItem(KEY, token);
  window.localStorage.setItem(EMAIL_KEY, email);
  emit();
}

export function clearSession() {
  window.localStorage.removeItem(KEY);
  window.localStorage.removeItem(EMAIL_KEY);
  emit();
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  const onStorage = (e: StorageEvent) => {
    if (e.key === KEY) listener();
  };
  window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", onStorage);
  };
}

export function useToken(): string | null {
  return useSyncExternalStore(subscribe, getToken, () => null);
}
