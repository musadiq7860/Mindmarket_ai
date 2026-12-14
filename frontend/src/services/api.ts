import type {
  Backtest,
  Candle,
  ChronologicalHoldout,
  DataQuality,
  FuturesSMA200Evaluation,
  FuturesWalkForward,
  FuturesSetup,
  Health,
  MLEvaluation,
  MarketTicker,
  PaperAccount,
  PaperRiskScenario,
  PaperTradeAction,
  ResearchSignal,
  RollingEvaluation,
  TestnetOrder,
  TestnetStatus,
} from '../types/api'

const baseUrl = (import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000/api/v1').replace(/\/$/, '')

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${baseUrl}${path}`, {
      ...init,
      headers: { 'Content-Type': 'application/json', ...init?.headers },
    })
  } catch {
    throw new Error('Research API is unavailable. Start the backend and try again.')
  }

  if (!response.ok) {
    const body = await response.json().catch(() => null) as { detail?: string } | null
    throw new Error(body?.detail ?? `Research API request failed (${response.status}).`)
  }
  return response.json() as Promise<T>
}

export const api = {
  health: () => request<Health>('/health'),
  candles: () => request<Candle[]>('/market/candles?symbol=XBTUSD&interval=1m&limit=300'),
  quality: () => request<DataQuality>('/market/quality?symbol=XBTUSD&interval=1m&limit=1000'),
  ticker: () => request<MarketTicker>('/market/ticker'),
  futuresTicker: () => request<MarketTicker>('/market/futures/ticker'),
  latestFuturesSetup: () => request<FuturesSetup>('/signals/futures/latest'),
  futuresBacktest: () =>
    request<FuturesWalkForward>('/signals/futures/backtest', { method: 'POST' }),
  futuresSma200Evaluation: () =>
    request<FuturesSMA200Evaluation>('/signals/futures/sma200/evaluation', { method: 'POST' }),
  latestSignal: () => request<ResearchSignal>('/signals/latest'),
  trainMl: (interval = '1m') =>
    request<MLEvaluation>(`/signals/ml/train?interval=${encodeURIComponent(interval)}`, {
      method: 'POST',
    }),
  paperRiskScenario: (input: {
    account_equity: string
    risk_percent: string
    direction: 'LONG' | 'SHORT'
    entry_price: string
    stop_loss: string
    leverage: string
  }) =>
    request<PaperRiskScenario>('/paper/risk-scenario', {
      method: 'POST',
      body: JSON.stringify(input),
    }),
  testnetStatus: () => request<TestnetStatus>('/futures/testnet/status'),
  placeTestnetOrder: (input: { side: 'BUY' | 'SELL'; quantity: string; price: string }) =>
    request<TestnetOrder>('/futures/testnet/orders', {
      method: 'POST',
      body: JSON.stringify({ ...input, confirmation: 'PLACE_TESTNET_ORDER' }),
    }),
  cancelTestnetOrder: (orderId: number) =>
    request<TestnetOrder>(`/futures/testnet/orders/${orderId}/cancel`, {
      method: 'POST',
      body: JSON.stringify({ confirmation: 'CANCEL_TESTNET_ORDER' }),
    }),
  paperAccount: () => request<PaperAccount>('/paper/account'),
  paperBuy: (quoteBudget: string) =>
    request<PaperTradeAction>('/paper/trades/buy', {
      method: 'POST',
      body: JSON.stringify({ quote_budget: quoteBudget }),
    }),
  paperSell: () => request<PaperTradeAction>('/paper/trades/sell', { method: 'POST' }),
  resetPaperAccount: (initialBalance: string) =>
    request<PaperAccount>('/paper/account/reset', {
      method: 'POST',
      body: JSON.stringify({
        initial_balance: initialBalance,
        confirmation: 'RESET_PAPER_ACCOUNT',
      }),
    }),
  backtest: (interval = '1m') =>
    request<Backtest>(`/signals/backtest?interval=${encodeURIComponent(interval)}`),
  holdout: (interval = '1m') =>
    request<ChronologicalHoldout>(`/signals/holdout?interval=${encodeURIComponent(interval)}`),
  rollingEvaluation: (interval = '1m', windowCount = 5) =>
    request<RollingEvaluation>(
      `/signals/rolling-evaluation?interval=${encodeURIComponent(interval)}&window_count=${windowCount}`,
    ),
  ingest: (interval = '1m', limit = 500) =>
    request(`/market/ingest?interval=${encodeURIComponent(interval)}&limit=${limit}`, {
      method: 'POST',
    }),
}
