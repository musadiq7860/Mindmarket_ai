from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator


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
