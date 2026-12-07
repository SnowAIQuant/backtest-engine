import type { Metadata } from "next";

import { StrategiesList } from "@/components/strategies/strategies-list";

export const metadata: Metadata = { title: "Strategies" };

export default function StrategiesPage() {
  return <StrategiesList />;
}
