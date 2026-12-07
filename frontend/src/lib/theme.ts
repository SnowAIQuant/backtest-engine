"use client";

import { useSyncExternalStore } from "react";

export type ThemeChoice = "light" | "dark" | "system";
import { THEME_KEY as KEY } from "@/lib/theme-script";

const listeners = new Set<() => void>();

function apply(choice: ThemeChoice) {
  const dark =
    choice === "dark" ||
    (choice === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.classList.toggle("dark", dark);
  document.documentElement.style.colorScheme = dark ? "dark" : "light";
}

export function getTheme(): ThemeChoice {
  if (typeof window === "undefined") return "system";
  return (window.localStorage.getItem(KEY) as ThemeChoice | null) ?? "system";
}

export function setTheme(choice: ThemeChoice) {
  window.localStorage.setItem(KEY, choice);
  apply(choice);
  listeners.forEach((l) => l());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  const media = window.matchMedia("(prefers-color-scheme: dark)");
  const onMedia = () => {
    if (getTheme() === "system") {
      apply("system");
      listener();
    }
  };
  media.addEventListener("change", onMedia);
  return () => {
    listeners.delete(listener);
    media.removeEventListener("change", onMedia);
  };
}

export function useTheme(): ThemeChoice {
  return useSyncExternalStore(subscribe, getTheme, () => "system");
}

/** True when the dark class is on <html>; updates whenever it changes. */
function subscribeDark(listener: () => void) {
  const observer = new MutationObserver(listener);
  observer.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
  return () => observer.disconnect();
}

export function useIsDark(): boolean {
  return useSyncExternalStore(
    subscribeDark,
    () => document.documentElement.classList.contains("dark"),
    () => false,
  );
}
