"use client";

import { useMemo } from "react";

import { useIsDark } from "@/lib/theme";

const ROLES = [
  "series-1",
  "series-2",
  "up",
  "down",
  "mid",
  "grid",
  "axis",
  "text-1",
  "text-2",
] as const;

export type VizColors = Record<(typeof ROLES)[number], string>;

/** Chart colors from the --viz-* CSS roles; recomputed when the theme flips. */
export function useVizColors(): VizColors {
  const dark = useIsDark();
  return useMemo(() => {
    const style = getComputedStyle(document.documentElement);
    const out = {} as VizColors;
    for (const role of ROLES) out[role] = style.getPropertyValue(`--viz-${role}`).trim();
    return out;
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `dark` is the trigger
  }, [dark]);
}
