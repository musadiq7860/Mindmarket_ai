from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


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
