import type { Metadata } from "next";

import { NewStrategy } from "@/components/strategies/new-strategy";

export const metadata: Metadata = { title: "New strategy" };

export default function NewStrategyPage() {
  return <NewStrategy />;
}
