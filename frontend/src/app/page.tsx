import { Button } from "@/components/ui/button";

export default function Home() {
  return (
    <main className="flex flex-1 flex-col items-center justify-center gap-6 p-8">
      <h1 className="text-4xl font-semibold tracking-tight">Backtesting Engine</h1>
      <p className="text-muted-foreground max-w-md text-center">
        Build, test and review trading strategies for Indian markets — no code required.
      </p>
      <Button disabled>Coming soon</Button>
    </main>
  );
}
