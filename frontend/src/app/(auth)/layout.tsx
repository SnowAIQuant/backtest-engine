import { CandlestickChart } from "lucide-react";
import Link from "next/link";

export default function AuthLayout({ children }: LayoutProps<"/">) {
  return (
    <main className="bg-muted/40 flex flex-1 flex-col items-center justify-center gap-6 p-4">
      <Link href="/" className="flex items-center gap-2 text-lg font-semibold">
        <CandlestickChart className="size-6" aria-hidden />
        Backtesting Engine
      </Link>
      <div className="w-full max-w-sm">{children}</div>
    </main>
  );
}
