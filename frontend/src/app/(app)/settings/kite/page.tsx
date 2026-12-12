import type { Metadata } from "next";

import { KiteReturn } from "@/components/kite/kite-return";

export const metadata: Metadata = { title: "Connecting Kite" };

export default function KiteReturnPage() {
  return <KiteReturn />;
}
