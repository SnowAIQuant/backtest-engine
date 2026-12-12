"use client";

import { QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";

import { ApiError } from "@/lib/api/client";
import { keys } from "@/lib/queries";

export function Providers({ children }: { children: React.ReactNode }) {
  const [client] = useState(() => {
    const queryClient: QueryClient = new QueryClient({
      // 409 from a price endpoint: Kite has ended the login, so ask for it again
      queryCache: new QueryCache({
        onError: (error) => {
          if (error instanceof ApiError && error.status === 409)
            void queryClient.invalidateQueries({ queryKey: keys.kite });
        },
      }),
      defaultOptions: {
        queries: {
          staleTime: 10_000,
          // Don't retry client errors (401/404/409...); retry network/server errors twice.
          retry: (count, error) => !(error instanceof ApiError && error.status < 500) && count < 2,
        },
      },
    });
    return queryClient;
  });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}
