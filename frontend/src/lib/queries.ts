"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  api,
  call,
  type KiteDownloadIn,
  type KiteStatus,
  type Optimisation,
  type OptimisationIn,
  type Run,
} from "@/lib/api/client";

const ACTIVE = new Set(["queued", "running"]);
export const isActive = (run: Pick<Run, "status">) => ACTIVE.has(run.status);

export const keys = {
  strategies: ["strategies"] as const,
  strategy: (id: number) => ["strategies", id] as const,
  versions: (id: number) => ["strategies", id, "versions"] as const,
  version: (id: number, v: number) => ["strategies", id, "versions", v] as const,
  backtests: (strategyId?: number) => ["backtests", { strategyId }] as const,
  backtest: (id: number) => ["backtest", id] as const,
  results: (id: number) => ["backtest", id, "results"] as const,
  prices: (id: number, instrument: string) => ["backtest", id, "prices", instrument] as const,
  me: ["me"] as const,
  kite: ["kite"] as const,
  optimisations: (strategyId: number) => ["optimisations", { strategyId }] as const,
  optimisation: (id: number) => ["optimisation", id] as const,
  trials: (id: number) => ["optimisation", id, "trials"] as const,
};

export function useMe() {
  return useQuery({ queryKey: keys.me, queryFn: () => call(api.GET("/auth/me")) });
}

export function useStrategies() {
  return useQuery({ queryKey: keys.strategies, queryFn: () => call(api.GET("/strategies")) });
}

export function useStrategy(id: number) {
  return useQuery({
    queryKey: keys.strategy(id),
    queryFn: () =>
      call(api.GET("/strategies/{strategy_id}", { params: { path: { strategy_id: id } } })),
  });
}

export function useVersions(id: number) {
  return useQuery({
    queryKey: keys.versions(id),
    queryFn: () =>
      call(
        api.GET("/strategies/{strategy_id}/versions", { params: { path: { strategy_id: id } } }),
      ),
  });
}

export function useVersion(id: number, version: number | null) {
  return useQuery({
    queryKey: keys.version(id, version ?? 0),
    enabled: version !== null,
    queryFn: () =>
      call(
        api.GET("/strategies/{strategy_id}/versions/{version}", {
          params: { path: { strategy_id: id, version: version ?? 0 } },
        }),
      ),
  });
}

/** Runs, polling every 1.5 s while any is queued or running. */
export function useBacktests(strategyId?: number) {
  return useQuery({
    queryKey: keys.backtests(strategyId),
    queryFn: () =>
      call(api.GET("/backtests", { params: { query: { strategy_id: strategyId, limit: 100 } } })),
    refetchInterval: (q) => (q.state.data?.some(isActive) ? 1500 : false),
  });
}

/** One run, polling every second until it finishes. */
export function useBacktest(id: number) {
  const client = useQueryClient();
  return useQuery({
    queryKey: keys.backtest(id),
    queryFn: async () => {
      const run = await call(api.GET("/backtests/{run_id}", { params: { path: { run_id: id } } }));
      if (!isActive(run)) void client.invalidateQueries({ queryKey: ["backtests"] });
      return run;
    },
    refetchInterval: (q) => (q.state.data && !isActive(q.state.data) ? false : 1000),
  });
}

export function useResults(id: number, enabled: boolean) {
  return useQuery({
    queryKey: keys.results(id),
    enabled,
    staleTime: Infinity, // results never change
    queryFn: () =>
      call(api.GET("/backtests/{run_id}/results", { params: { path: { run_id: id } } })),
  });
}

export function usePrices(id: number, instrument: string | null) {
  return useQuery({
    queryKey: keys.prices(id, instrument ?? ""),
    enabled: instrument !== null,
    staleTime: Infinity,
    queryFn: () =>
      call(
        api.GET("/backtests/{run_id}/prices", {
          params: { path: { run_id: id }, query: { instrument: instrument ?? "" } },
        }),
      ),
  });
}

export function useStartBacktest() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: {
      strategy_id: number;
      version?: number;
      fill_mode: "next_open" | "signal_close";
      benchmark: string | null;
    }) => call(api.POST("/backtests", { body })),
    onSuccess: () => client.invalidateQueries({ queryKey: ["backtests"] }),
  });
}

/** Natural language -> a spec proposal (never saved or run by itself). */
export function useAiStrategy() {
  return useMutation({
    mutationFn: (body: { text: string; current_spec?: Record<string, unknown> | null }) =>
      call(api.POST("/ai/strategy-from-text", { body })),
  });
}

export function useDeleteStrategy() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: number) =>
      call(api.DELETE("/strategies/{strategy_id}", { params: { path: { strategy_id: id } } })),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: keys.strategies });
      void client.invalidateQueries({ queryKey: ["backtests"] });
    },
  });
}

// ------------------------------------------------------------------ optimisation

const optActive = (o: Optimisation) => ACTIVE.has(o.status) || o.holdout.status === "running";

export function useOptimisations(strategyId: number) {
  return useQuery({
    queryKey: keys.optimisations(strategyId),
    queryFn: () =>
      call(api.GET("/optimisations", { params: { query: { strategy_id: strategyId } } })),
    refetchInterval: (q) => (q.state.data?.some(optActive) ? 2000 : false),
  });
}

/** One optimisation, polling while trials or the holdout test are running. */
export function useOptimisation(id: number) {
  return useQuery({
    queryKey: keys.optimisation(id),
    queryFn: () =>
      call(
        api.GET("/optimisations/{optimisation_id}", {
          params: { path: { optimisation_id: id } },
        }),
      ),
    refetchInterval: (q) => (q.state.data && !optActive(q.state.data) ? false : 1500),
  });
}

export function useTrials(id: number, enabled: boolean) {
  return useQuery({
    queryKey: keys.trials(id),
    enabled,
    staleTime: Infinity, // only fetched once the optimisation has finished
    queryFn: () =>
      call(
        api.GET("/optimisations/{optimisation_id}/trials", {
          params: { path: { optimisation_id: id } },
        }),
      ),
  });
}

export function useStartOptimisation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: OptimisationIn) => call(api.POST("/optimisations", { body })),
    onSuccess: () => client.invalidateQueries({ queryKey: ["optimisations"] }),
  });
}

export function useRevealHoldout(id: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () =>
      call(
        api.POST("/optimisations/{optimisation_id}/holdout", {
          params: { path: { optimisation_id: id } },
        }),
      ),
    onSuccess: (o) => client.setQueryData(keys.optimisation(id), o),
  });
}

export function useDeleteOptimisation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: number) =>
      call(
        api.DELETE("/optimisations/{optimisation_id}", {
          params: { path: { optimisation_id: id } },
        }),
      ),
    onSuccess: () => client.invalidateQueries({ queryKey: ["optimisations"] }),
  });
}

// ------------------------------------------------------------------ reference data

export function useIndicators() {
  return useQuery({
    queryKey: ["indicators"],
    staleTime: Infinity,
    queryFn: () => call(api.GET("/indicators")),
  });
}

export function useChargesProfiles() {
  return useQuery({
    queryKey: ["charges-profiles"],
    staleTime: Infinity,
    queryFn: () => call(api.GET("/charges-profiles")),
  });
}

export function useInstrumentSearch(q: string) {
  return useQuery({
    queryKey: ["instruments", q],
    staleTime: 60_000,
    queryFn: () => call(api.GET("/instruments", { params: { query: { q, limit: 8 } } })),
  });
}

/** Server validation of a spec; keeps showing the last answer while the next one loads. */
export function useValidation(spec: unknown) {
  return useQuery({
    queryKey: ["validate", spec],
    placeholderData: (previous) => previous,
    staleTime: Infinity,
    queryFn: () =>
      call(api.POST("/strategies/validate", { body: { spec: spec as Record<string, unknown> } })),
  });
}

// ------------------------------------------------------------------ Zerodha Kite

const kiteBusy = (k: KiteStatus | undefined) =>
  k?.download?.status === "queued" || k?.download?.status === "running";

/** The Kite login and latest download, polling while one runs. */
export function useKiteStatus() {
  const client = useQueryClient();
  return useQuery({
    queryKey: keys.kite,
    queryFn: async () => {
      const before = client.getQueryData<KiteStatus>(keys.kite);
      const now = await call(api.GET("/kite/status"));
      if (kiteBusy(before) && !kiteBusy(now))
        void client.invalidateQueries({ queryKey: ["instruments"] });
      return now;
    },
    refetchInterval: (q) => (kiteBusy(q.state.data) ? 1500 : false),
  });
}

/** Every instrument with stored prices (the API's maximum page). */
export function useLoadedInstruments() {
  return useQuery({
    queryKey: ["instruments", { all: true }],
    queryFn: () => call(api.GET("/instruments", { params: { query: { limit: 100 } } })),
  });
}

export function useKiteLogin() {
  return useMutation({ mutationFn: () => call(api.POST("/kite/login-url")) });
}

function useKiteMutation<T>(mutationFn: (body: T) => Promise<KiteStatus>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn,
    onSuccess: (status) => client.setQueryData(keys.kite, status),
  });
}

export const useConnectKite = () =>
  useKiteMutation((body: { request_token: string; state: string }) =>
    call(api.POST("/kite/session", { body })),
  );

export const useDisconnectKite = () =>
  useKiteMutation<void>(() => call(api.DELETE("/kite/session")));

export const useStartKiteDownload = () =>
  useKiteMutation((body: KiteDownloadIn) => call(api.POST("/kite/download", { body })));
