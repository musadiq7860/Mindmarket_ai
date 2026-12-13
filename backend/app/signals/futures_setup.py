from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal

from backend.app.market_data.binance import CandlePayload
from backend.app.market_data.service import interval_duration
from backend.app.signals.engine import (
    FAST_EMA_PERIOD,
    MINIMUM_CANDLES,
    MOMENTUM_PERIOD,
    MOMENTUM_THRESHOLD,
    SLOW_EMA_PERIOD,
    TREND_THRESHOLD,
    ema,
)

FUTURES_SETUP_RULE_VERSION = "ema20-50-momentum5-atr14-futures-v1"
ATR_PERIOD = 14
PRICE_QUANTUM = Decimal("0.01")


@dataclass(frozen=True)
class FuturesSetup:
    direction: Literal["LONG", "SHORT", "NO_TRADE"]
    reason: str
    symbol: str
    interval: str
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


def evaluate_futures_setup(
    candles: list[CandlePayload],
    *,
    symbol: str,
    interval: str = "5m",
    now: datetime | None = None,
) -> FuturesSetup:
    current_time = _as_utc(now or datetime.now(UTC))
    duration = interval_duration(interval)
    closed = sorted(
        (candle for candle in candles if _as_utc(candle.close_time) <= current_time),
        key=lambda candle: candle.open_time,
    )
    if len(closed) < MINIMUM_CANDLES:
        return _no_trade(
            symbol=symbol,
            interval=interval,
            now=current_time,
            reason=f"Need at least {MINIMUM_CANDLES} closed candles for the research rule.",
        )

    sample = closed[-MINIMUM_CANDLES:]
    for previous, current in zip(sample, sample[1:], strict=False):
        if _as_utc(current.open_time) - _as_utc(previous.open_time) > duration:
            return _no_trade(
                symbol=symbol,
                interval=interval,
                now=current_time,
                reason="Recent futures candles contain a gap; wait for complete data.",
            )

    latest = sample[-1]
    latest_close_time = _as_utc(latest.close_time)
    if current_time - latest_close_time > duration * 3:
        return _no_trade(
            symbol=symbol,
            interval=interval,
            now=current_time,
            reason="Futures data is stale; wait for a fresh closed candle.",
            candle_time=latest_close_time,
            reference_price=latest.close,
        )

    valid_until = latest_close_time + duration
    if current_time >= valid_until:
        return _no_trade(
            symbol=symbol,
            interval=interval,
            now=current_time,
            reason="The latest futures setup has expired; wait for a fresh closed candle.",
            candle_time=latest_close_time,
            reference_price=latest.close,
        )

    closes = [float(candle.close) for candle in sample]
    if any(not price > 0 for price in closes):
        return _no_trade(
            symbol=symbol,
            interval=interval,
            now=current_time,
            reason="A futures candle has an invalid non-positive close.",
            candle_time=latest_close_time,
            reference_price=latest.close,
        )

    fast_ema = ema(closes, FAST_EMA_PERIOD)
    slow_ema = ema(closes, SLOW_EMA_PERIOD)
    momentum = closes[-1] / closes[-MOMENTUM_PERIOD - 1] - 1
    trend_spread = fast_ema / slow_ema - 1
    true_ranges = _true_ranges(sample)
    atr_value = sum(true_ranges[-ATR_PERIOD:]) / ATR_PERIOD
    if not atr_value > 0:
        return _no_trade(
            symbol=symbol,
            interval=interval,
            now=current_time,
            reason="Volatility range is invalid; no setup levels were produced.",
            candle_time=latest_close_time,
            reference_price=latest.close,
        )

    direction: Literal["LONG", "SHORT", "NO_TRADE"]
    if trend_spread >= TREND_THRESHOLD and momentum >= MOMENTUM_THRESHOLD:
        direction = "LONG"
        reason = "The experimental trend and momentum filters align upward."
    elif trend_spread <= -TREND_THRESHOLD and momentum <= -MOMENTUM_THRESHOLD:
        direction = "SHORT"
        reason = "The experimental trend and momentum filters align downward."
    else:
        return _no_trade(
            symbol=symbol,
            interval=interval,
            now=current_time,
            reason="Trend and momentum filters do not align; no setup levels were produced.",
            candle_time=latest_close_time,
            reference_price=latest.close,
        )

    reference = latest.close
    atr = _price(Decimal(str(atr_value)))
    quarter_atr = _price(atr * Decimal("0.25"))
    if direction == "LONG":
        entry_low = _price(reference - quarter_atr)
        entry_high = reference
        stop_loss = _price(entry_low - atr)
        targets = tuple(_price(entry_high + atr * multiple) for multiple in (1, 2, 3))
    else:
        entry_low = reference
        entry_high = _price(reference + quarter_atr)
        stop_loss = _price(entry_high + atr)
        targets = tuple(_price(entry_low - atr * multiple) for multiple in (1, 2, 3))

    return FuturesSetup(
        direction=direction,
        reason=reason,
        symbol=symbol,
        interval=interval,
        rule_version=FUTURES_SETUP_RULE_VERSION,
        candle_time=latest_close_time,
        generated_at=current_time,
        valid_until=valid_until,
        reference_price=reference,
        atr=atr,
        entry_low=entry_low,
        entry_high=entry_high,
        target_1=targets[0],
        target_2=targets[1],
        target_3=targets[2],
        stop_loss=stop_loss,
    )


def _true_ranges(candles: list[CandlePayload]) -> list[float]:
    result: list[float] = []
    previous_close: float | None = None
    for candle in candles:
        high = float(candle.high)
        low = float(candle.low)
        true_range = high - low
        if previous_close is not None:
            true_range = max(true_range, abs(high - previous_close), abs(low - previous_close))
        result.append(true_range)
        previous_close = float(candle.close)
    return result


def _no_trade(
    *,
    symbol: str,
    interval: str,
    now: datetime,
    reason: str,
    candle_time: datetime | None = None,
    reference_price: Decimal | None = None,
) -> FuturesSetup:
    return FuturesSetup(
        direction="NO_TRADE",
        reason=reason,
        symbol=symbol,
        interval=interval,
        rule_version=FUTURES_SETUP_RULE_VERSION,
        candle_time=candle_time,
        generated_at=now,
        valid_until=None,
        reference_price=reference_price,
        atr=None,
        entry_low=None,
        entry_high=None,
        target_1=None,
        target_2=None,
        target_3=None,
        stop_loss=None,
    )


def _price(value: Decimal) -> Decimal:
    return value.quantize(PRICE_QUANTUM)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
