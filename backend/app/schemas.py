from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class CandleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    venue: str
    symbol: str
    interval: str
    open_time: datetime
    close_time: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
    quote_volume: Decimal
    trade_count: int
    taker_buy_base_volume: Decimal
    taker_buy_quote_volume: Decimal
    is_closed: bool
    source: str

    @field_validator("open_time", "close_time")
    @classmethod
    def normalize_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


class ComponentHealth(BaseModel):
    status: Literal["available", "blocked", "unavailable"]
    detail: str


class HealthRead(BaseModel):
    status: Literal["healthy", "degraded"]
    database: ComponentHealth
    market_data: ComponentHealth
    market_data_provider: str
    research_only: bool
    license_confirmed: bool
    checked_at: datetime


class IngestRead(BaseModel):
    symbol: str
    interval: str
    received: int
    inserted: int
    updated: int
    latest_open_time: datetime | None
    message: str


class DataQualityRead(BaseModel):
    symbol: str
    interval: str
    inspected_candles: int
    missing_intervals: int
    checked_at: datetime


class MarketTickerRead(BaseModel):
    venue: str
    symbol: str
    price: Decimal
    observed_at: datetime
    price_type: Literal["last_trade"] = "last_trade"

    @field_validator("observed_at")
    @classmethod
    def normalize_ticker_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


class ResearchSignalRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    direction: Literal["BUY", "SELL", "HOLD", "NO_TRADE"]
    symbol: str
    venue: str
    interval: str
    candle_time: datetime | None
    generated_at: datetime
    entry_price: Decimal | None
    reason: str
    evidence: dict[str, float | int | str]
    rule_version: str
    validation_status: str
    recorded: bool = True

    @field_validator("candle_time", "generated_at")
    @classmethod
    def normalize_signal_timestamp(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


class BacktestRead(BaseModel):
    venue: str
    symbol: str
    interval: str
    rule_version: str
    candle_count: int
    evaluation_candle_count: int
    warmup_candle_count: int
    excluded_candles: int
    evaluated_signals: int
    start_time: datetime
    end_time: datetime
    initial_balance: float
    final_balance: float
    total_return_pct: float
    buy_and_hold_return_pct: float
    max_drawdown_pct: float
    completed_trades: int
    winning_trades: int
    win_rate_pct: float
    fees_paid: float
    slippage_paid: float
    fee_bps: float
    slippage_bps: float
    execution_assumption: str
    validation_status: Literal["unvalidated"] = "unvalidated"

    @field_validator("start_time", "end_time")
    @classmethod
    def normalize_backtest_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


class ChronologicalHoldoutRead(BaseModel):
    venue: str
    symbol: str
    interval: str
    rule_version: str
    split_percent: int
    total_candles: int
    excluded_candles: int
    development: BacktestRead
    holdout: BacktestRead
    validation_status: Literal["unvalidated"] = "unvalidated"
    disclaimer: str


class RollingEvaluationRead(BaseModel):
    venue: str
    symbol: str
    interval: str
    rule_version: str
    total_candles: int
    excluded_candles: int
    window_count: int
    mean_return_pct: float
    median_return_pct: float
    mean_buy_and_hold_return_pct: float
    positive_windows: int
    windows: list[BacktestRead]
    validation_status: Literal["unvalidated"] = "unvalidated"
    disclaimer: str


class FuturesSetupRead(BaseModel):
    venue: str
    symbol: str
    interval: str
    direction: Literal["LONG", "SHORT", "NO_TRADE"]
    setup_type: Literal["DAY TRADE", "NO TRADE"]
    validation_status: Literal["disabled"] = "disabled"
    rule_version: str
    candle_time: datetime | None
    generated_at: datetime
    valid_until: datetime | None
    reference_price: Decimal | None
    atr: Decimal | None
    entry_low: Decimal | None
    entry_high: Decimal | None
    target_1: Decimal | None
    target_2: Decimal | None
    target_3: Decimal | None
    stop_loss: Decimal | None
    reason: str
    display_timezone: Literal["Asia/Karachi"] = "Asia/Karachi"
    leverage_notice: str
    sizing_notice: str
    disclaimer: str
    live_orders_enabled: Literal[False] = False

    @field_validator("candle_time", "generated_at", "valid_until")
    @classmethod
    def normalize_futures_timestamp(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


class MLEvaluationRead(BaseModel):
    venue: str
    symbol: str
    interval: str
    model_version: str
    candle_count: int
    feature_sample_count: int
    training_sample_count: int
    holdout_sample_count: int
    training_start_time: datetime
    training_end_time: datetime
    holdout_start_time: datetime
    holdout_end_time: datetime
    holdout_accuracy_pct: float
    majority_baseline_accuracy_pct: float
    balanced_accuracy_pct: float | None
    up_predictions: int
    down_predictions: int
    validation_status: Literal["unvalidated"] = "unvalidated"
    disclaimer: str

    @field_validator(
        "training_start_time",
        "training_end_time",
        "holdout_start_time",
        "holdout_end_time",
    )
    @classmethod
    def normalize_ml_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


class FuturesBacktestWindowRead(BaseModel):
    start_time: datetime
    end_time: datetime
    evaluation_candles: int
    completed_trades: int
    winning_trades: int
    total_return_pct: float
    buy_and_hold_return_pct: float
    max_drawdown_pct: float
    fees_paid: float
    slippage_paid: float
    funding_paid: float
    profit_factor: float | None

    @field_validator("start_time", "end_time")
    @classmethod
    def normalize_futures_backtest_time(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


class FuturesWalkForwardRead(BaseModel):
    venue: Literal["binance_usdm_futures"] = "binance_usdm_futures"
    symbol: str
    interval: str
    rule_version: str
    candle_count: int
    funding_rate_count: int
    initial_balance: float
    fee_bps_per_side: float
    slippage_bps_per_side: float
    window_count: int
    positive_windows: int
    mean_return_pct: float
    median_return_pct: float
    mean_buy_and_hold_return_pct: float
    total_trades: int
    windows: list[FuturesBacktestWindowRead]
    validation_status: Literal["unvalidated"] = "unvalidated"
    disclaimer: str


class FuturesSMA200PeriodRead(BaseModel):
    start_time: datetime
    end_time: datetime
    total_return_pct: float
    buy_and_hold_return_pct: float
    max_drawdown_pct: float
    position_changes: int
    exposure_pct: float
    fees_paid: float
    slippage_paid: float
    funding_paid: float

    @field_validator("start_time", "end_time")
    @classmethod
    def normalize_sma200_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


class FuturesSMA200EvaluationRead(BaseModel):
    venue: Literal["binance_usdm_futures"] = "binance_usdm_futures"
    symbol: str
    interval: Literal["1d"] = "1d"
    rule_version: str
    candle_count: int
    funding_rate_count: int
    split_time: datetime
    initial_balance: float
    fee_bps_per_side: float
    slippage_bps_per_side: float
    development: FuturesSMA200PeriodRead
    holdout: FuturesSMA200PeriodRead
    stressed_holdout: FuturesSMA200PeriodRead
    full_sample: FuturesSMA200PeriodRead
    validation_status: Literal["unvalidated"] = "unvalidated"
    disclaimer: str

    @field_validator("split_time")
    @classmethod
    def normalize_sma200_split_time(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


class PaperRiskRequest(BaseModel):
    account_equity: Decimal = Field(gt=0, le=Decimal("1000000000"))
    risk_percent: Decimal = Field(gt=0, le=Decimal("100"))
    direction: Literal["LONG", "SHORT"]
    entry_price: Decimal = Field(gt=0, le=Decimal("1000000000"))
    stop_loss: Decimal = Field(gt=0, le=Decimal("1000000000"))
    leverage: Decimal = Field(gt=0, le=Decimal("125"))

    @model_validator(mode="after")
    def validate_stop_side(self):
        if self.direction == "LONG" and self.stop_loss >= self.entry_price:
            raise ValueError("A long scenario requires a stop below its entry.")
        if self.direction == "SHORT" and self.stop_loss <= self.entry_price:
            raise ValueError("A short scenario requires a stop above its entry.")
        return self


class PaperRiskRead(BaseModel):
    risk_budget: Decimal
    unit_risk: Decimal
    quantity: Decimal
    notional: Decimal
    initial_margin: Decimal
    estimated_loss_at_stop: Decimal
    stop_loss_percent_of_initial_margin: Decimal
    theoretical_margin_exhaustion_price: Decimal
    stop_loss_beyond_theoretical_margin_exhaustion: bool
    initial_margin_exceeds_equity: bool
    disclaimer: str
    live_orders_enabled: Literal[False] = False


class TestnetStatusRead(BaseModel):
    venue: Literal["binance_usdm_testnet"] = "binance_usdm_testnet"
    symbol: str
    trading_enabled: bool
    credentials_configured: bool
    can_submit_orders: bool
    maximum_order_notional_usdt: Decimal
    live_orders_enabled: Literal[False] = False


class TestnetLimitOrderRequest(BaseModel):
    side: Literal["BUY", "SELL"]
    quantity: Decimal = Field(gt=0, le=Decimal("1"))
    price: Decimal = Field(gt=0, le=Decimal("1000000000"))
    confirmation: Literal["PLACE_TESTNET_ORDER"]


class TestnetCancelRequest(BaseModel):
    confirmation: Literal["CANCEL_TESTNET_ORDER"]


class TestnetOrderRead(BaseModel):
    venue: Literal["binance_usdm_testnet"] = "binance_usdm_testnet"
    order_id: int
    client_order_id: str
    symbol: str
    side: Literal["BUY", "SELL"]
    status: str
    order_type: str
    quantity: Decimal
    price: Decimal
    live_orders_enabled: Literal[False] = False


class PaperBuyRequest(BaseModel):
    quote_budget: Decimal = Field(gt=0, le=Decimal("1000000000"))


class PaperAccountResetRequest(BaseModel):
    initial_balance: Decimal = Field(gt=0, le=Decimal("1000000000"))
    confirmation: Literal["RESET_PAPER_ACCOUNT"]


class PaperPositionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    venue: str
    symbol: str
    quantity: Decimal
    average_entry_price: Decimal
    cost_basis: Decimal
    mark_price: Decimal | None
    liquidation_value: Decimal | None
    unrealized_pnl: Decimal | None


class PaperTradeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    venue: str
    symbol: str
    interval: str
    side: Literal["BUY", "SELL"]
    quantity: Decimal
    market_price: Decimal
    execution_price: Decimal
    quote_amount: Decimal
    fee: Decimal
    slippage: Decimal
    realized_pnl: Decimal
    signal_direction: Literal["BUY", "SELL", "HOLD", "NO_TRADE"] | None
    signal_candle_time: datetime | None
    created_at: datetime

    @field_validator("signal_candle_time", "created_at")
    @classmethod
    def normalize_paper_trade_timestamp(
        cls,
        value: datetime | None,
    ) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


class PaperAccountRead(BaseModel):
    id: int
    initial_balance: Decimal
    cash_balance: Decimal
    equity: Decimal | None
    realized_pnl: Decimal
    unrealized_pnl: Decimal | None
    total_return_pct: Decimal | None
    position: PaperPositionRead | None
    recent_trades: list[PaperTradeRead]
    market_data_as_of: datetime | None
    market_data_fresh: bool
    fee_bps_per_side: Decimal
    slippage_bps_per_side: Decimal
    live_orders_enabled: Literal[False] = False

    @field_validator("market_data_as_of")
    @classmethod
    def normalize_paper_market_timestamp(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


class PaperTradeActionRead(BaseModel):
    trade: PaperTradeRead
    account: PaperAccountRead
