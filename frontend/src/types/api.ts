export type ComponentHealth = {
  status: 'available' | 'blocked' | 'unavailable'
  detail: string
}

export type Health = {
  status: 'healthy' | 'degraded'
  database: ComponentHealth
  market_data: ComponentHealth
  market_data_provider: string
  research_only: boolean
  license_confirmed: boolean
  checked_at: string
}

export type Candle = {
  venue: string
  symbol: string
  interval: string
  open_time: string
  close_time: string
  open: string
  high: string
  low: string
  close: string
  volume: string
  quote_volume: string
  trade_count: number
  taker_buy_base_volume: string
  taker_buy_quote_volume: string
  is_closed: boolean
  source: string
}

export type DataQuality = {
  symbol: string
  interval: string
  inspected_candles: number
  missing_intervals: number
  checked_at: string
}

export type MarketTicker = {
  venue: string
  symbol: string
  price: string
  observed_at: string
  price_type: 'last_trade'
}

export type FuturesSetup = {
  venue: string
  symbol: string
  interval: string
  direction: 'LONG' | 'SHORT' | 'NO_TRADE'
  setup_type: 'DAY TRADE' | 'NO TRADE'
  validation_status: 'disabled'
  rule_version: string
  candle_time: string | null
  generated_at: string
  valid_until: string | null
  reference_price: string | null
  atr: string | null
  entry_low: string | null
  entry_high: string | null
  target_1: string | null
  target_2: string | null
  target_3: string | null
  stop_loss: string | null
  reason: string
  display_timezone: 'Asia/Karachi'
  leverage_notice: string
  sizing_notice: string
  disclaimer: string
  live_orders_enabled: false
}

export type MLEvaluation = {
  venue: string
  symbol: string
  interval: string
  model_version: string
  candle_count: number
  feature_sample_count: number
  training_sample_count: number
  holdout_sample_count: number
  training_start_time: string
  training_end_time: string
  holdout_start_time: string
  holdout_end_time: string
  holdout_accuracy_pct: number
  majority_baseline_accuracy_pct: number
  balanced_accuracy_pct: number | null
  up_predictions: number
  down_predictions: number
  validation_status: 'unvalidated'
  disclaimer: string
}

export type FuturesBacktestWindow = {
  start_time: string
  end_time: string
  evaluation_candles: number
  completed_trades: number
  winning_trades: number
  total_return_pct: number
  buy_and_hold_return_pct: number
  max_drawdown_pct: number
  fees_paid: number
  slippage_paid: number
  funding_paid: number
  profit_factor: number | null
}

export type FuturesWalkForward = {
  venue: 'binance_usdm_futures'
  symbol: string
  interval: string
  rule_version: string
  candle_count: number
  funding_rate_count: number
  initial_balance: number
  fee_bps_per_side: number
  slippage_bps_per_side: number
  window_count: number
  positive_windows: number
  mean_return_pct: number
  median_return_pct: number
  mean_buy_and_hold_return_pct: number
  total_trades: number
  windows: FuturesBacktestWindow[]
  validation_status: 'unvalidated'
  disclaimer: string
}

export type FuturesSMA200Period = {
  start_time: string
  end_time: string
  total_return_pct: number
  buy_and_hold_return_pct: number
  max_drawdown_pct: number
  position_changes: number
  exposure_pct: number
  fees_paid: number
  slippage_paid: number
  funding_paid: number
}

export type FuturesSMA200Evaluation = {
  venue: 'binance_usdm_futures'
  symbol: string
  interval: '1d'
  rule_version: string
  candle_count: number
  funding_rate_count: number
  split_time: string
  initial_balance: number
  fee_bps_per_side: number
  slippage_bps_per_side: number
  development: FuturesSMA200Period
  holdout: FuturesSMA200Period
  stressed_holdout: FuturesSMA200Period
  full_sample: FuturesSMA200Period
  validation_status: 'unvalidated'
  disclaimer: string
}

export type PaperRiskScenario = {
  risk_budget: string
  unit_risk: string
  quantity: string
  notional: string
  initial_margin: string
  estimated_loss_at_stop: string
  stop_loss_percent_of_initial_margin: string
  theoretical_margin_exhaustion_price: string
  stop_loss_beyond_theoretical_margin_exhaustion: boolean
  initial_margin_exceeds_equity: boolean
  disclaimer: string
  live_orders_enabled: false
}

export type TestnetStatus = {
  venue: 'binance_usdm_testnet'
  symbol: string
  trading_enabled: boolean
  credentials_configured: boolean
  can_submit_orders: boolean
  maximum_order_notional_usdt: string
  live_orders_enabled: false
}

export type TestnetOrder = {
  venue: 'binance_usdm_testnet'
  order_id: number
  client_order_id: string
  symbol: string
  side: 'BUY' | 'SELL'
  status: string
  order_type: string
  quantity: string
  price: string
  live_orders_enabled: false
}

export type ResearchSignal = {
  direction: 'BUY' | 'SELL' | 'HOLD' | 'NO_TRADE'
  symbol: string
  venue: string
  interval: string
  candle_time: string | null
  generated_at: string
  entry_price: string | null
  reason: string
  evidence: Record<string, number | string>
  rule_version: string
  validation_status: string
  recorded: boolean
}

export type Backtest = {
  venue: string
  symbol: string
  interval: string
  rule_version: string
  candle_count: number
  evaluation_candle_count: number
  warmup_candle_count: number
  excluded_candles: number
  evaluated_signals: number
  start_time: string
  end_time: string
  initial_balance: number
  final_balance: number
  total_return_pct: number
  buy_and_hold_return_pct: number
  max_drawdown_pct: number
  completed_trades: number
  winning_trades: number
  win_rate_pct: number
  fees_paid: number
  slippage_paid: number
  fee_bps: number
  slippage_bps: number
  execution_assumption: string
  validation_status: 'unvalidated'
}

export type ChronologicalHoldout = {
  venue: string
  symbol: string
  interval: string
  rule_version: string
  split_percent: number
  total_candles: number
  excluded_candles: number
  development: Backtest
  holdout: Backtest
  validation_status: 'unvalidated'
  disclaimer: string
}

export type RollingEvaluation = {
  venue: string
  symbol: string
  interval: string
  rule_version: string
  total_candles: number
  excluded_candles: number
  window_count: number
  mean_return_pct: number
  median_return_pct: number
  mean_buy_and_hold_return_pct: number
  positive_windows: number
  windows: Backtest[]
  validation_status: 'unvalidated'
  disclaimer: string
}

export type PaperPosition = {
  venue: string
  symbol: string
  quantity: string
  average_entry_price: string
  cost_basis: string
  mark_price: string | null
  liquidation_value: string | null
  unrealized_pnl: string | null
}

export type PaperTrade = {
  id: number
  venue: string
  symbol: string
  interval: string
  side: 'BUY' | 'SELL'
  quantity: string
  market_price: string
  execution_price: string
  quote_amount: string
  fee: string
  slippage: string
  realized_pnl: string
  signal_direction: ResearchSignal['direction'] | null
  signal_candle_time: string | null
  created_at: string
}

export type PaperAccount = {
  id: number
  initial_balance: string
  cash_balance: string
  equity: string | null
  realized_pnl: string
  unrealized_pnl: string | null
  total_return_pct: string | null
  position: PaperPosition | null
  recent_trades: PaperTrade[]
  market_data_as_of: string | null
  market_data_fresh: boolean
  fee_bps_per_side: string
  slippage_bps_per_side: string
  live_orders_enabled: false
}

export type PaperTradeAction = {
  trade: PaperTrade
  account: PaperAccount
}
