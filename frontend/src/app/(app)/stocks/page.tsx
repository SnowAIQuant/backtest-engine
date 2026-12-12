import type { Metadata } from "next";

import { StocksList } from "@/components/stocks/stocks-list";

export const metadata: Metadata = { title: "Stocks" };

export default function StocksPage() {
  return <StocksList />;
}
