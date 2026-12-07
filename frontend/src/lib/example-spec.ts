/** A starting point for the paste-JSON editor (docs/examples/ema_crossover.json). */
export const EXAMPLE_SPEC = {
  spec_version: "1.0",
  metadata: {
    name: "EMA 20/50 crossover",
    description: "Go long when the 20 EMA crosses above the 50 EMA; exit on the reverse cross.",
    version: 1,
  },
  universe: {
    instruments: [
      {
        type: "equity",
        exchange: "NSE",
        symbol: "RELIANCE",
      },
      {
        type: "equity",
        exchange: "NSE",
        symbol: "INFY",
      },
    ],
    segment: "equity_delivery",
  },
  timeframe: "1d",
  entry: {
    long: {
      type: "compare",
      left: {
        type: "indicator",
        ind: "EMA",
        params: {
          period: 20,
        },
        source: "close",
      },
      op: "crosses_above",
      right: {
        type: "indicator",
        ind: "EMA",
        params: {
          period: 50,
        },
        source: "close",
      },
    },
  },
  exit: {
    long: {
      type: "compare",
      left: {
        type: "indicator",
        ind: "EMA",
        params: {
          period: 20,
        },
        source: "close",
      },
      op: "crosses_below",
      right: {
        type: "indicator",
        ind: "EMA",
        params: {
          period: 50,
        },
        source: "close",
      },
    },
    stop_loss: {
      type: "pct",
      percent: 8,
    },
  },
  sizing: {
    type: "percent_equity",
    percent: 50,
  },
  backtest: {
    start_date: "2018-01-01",
    end_date: "2024-12-31",
    initial_capital: 1000000,
    slippage: {
      type: "pct",
      percent: 0.05,
    },
    charges_profile: "zerodha_equity_delivery",
  },
} as const;
