from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from backend.app.models import Candle

SignalDirection = Literal["BUY", "SELL", "HOLD", "NO_TRADE"]
RULE_VERSION = "ema-momentum-v1"
FAST_EMA_PERIOD = 20
SLOW_EMA_PERIOD = 50
MOMENTUM_PERIOD = 5
MINIMUM_CANDLES = 60
TREND_THRESHOLD = 0.001
MOMENTUM_THRESHOLD = 0.001


@dataclass(frozen=True)
class SignalEvaluation:
    direction: SignalDirection
    reason: str
    candle_time: datetime | None
    entry_price: float | None
    evidence: dict[str, float | int | str]


def evaluate_signal(
    candles: list[Candle],
    interval_duration: timedelta,
    *,
    now: datetime | None = None,
) -> SignalEvaluation:
    current_time = now or datetime.now(UTC)
    closed = sorted(
        (candle for candle in candles if candle.is_closed),
        key=lambda candle: candle.open_time,
    )
    if len(closed) < MINIMUM_CANDLES:
        return SignalEvaluation(
            direction="NO_TRADE",
            reason=f"Need at least {MINIMUM_CANDLES} closed candles to evaluate this baseline.",
            candle_time=None,
            entry_price=None,
            evidence={"closed_candles": len(closed), "required_candles": MINIMUM_CANDLES},
        )

    sample = closed[-MINIMUM_CANDLES:]
    for previous, current in zip(sample, sample[1:], strict=False):
        if current.open_time - previous.open_time > interval_duration:
            return _no_trade(
                "Recent candle history contains a gap; wait for complete data.",
                sample[-1],
                {"closed_candles": len(sample), "data_gap": 1},
            )

    latest = sample[-1]
    latest_close_time = _as_utc(latest.close_time)
    if latest_close_time > _as_utc(current_time):
        return _no_trade(
            "The latest candle has not closed yet.",
            latest,
            {"closed_candles": len(sample), "stale_candle": 1},
        )
    if _as_utc(current_time) - latest_close_time > interval_duration * 3:
        return _no_trade(
            "Market data is stale; wait for a fresh closed candle.",
            latest,
            {"closed_candles": len(sample), "stale_candle": 1},
        )

    closes = [float(candle.close) for candle in sample]
    if any(not price > 0 for price in closes):
        return _no_trade(
            "A candle has an invalid non-positive close.",
            latest,
            {"closed_candles": len(sample), "invalid_price": 1},
        )

    fast_ema = _ema(closes, FAST_EMA_PERIOD)
    slow_ema = _ema(closes, SLOW_EMA_PERIOD)
    momentum = closes[-1] / closes[-MOMENTUM_PERIOD - 1] - 1
    trend_spread = fast_ema / slow_ema - 1
    evidence: dict[str, float | int | str] = {
        "closed_candles": len(sample),
        "fast_ema_period": FAST_EMA_PERIOD,
        "slow_ema_period": SLOW_EMA_PERIOD,
        "fast_ema": round(fast_ema, 8),
        "slow_ema": round(slow_ema, 8),
        "trend_spread_pct": round(trend_spread * 100, 4),
        "momentum_period": MOMENTUM_PERIOD,
        "momentum_pct": round(momentum * 100, 4),
        "trend_threshold_pct": TREND_THRESHOLD * 100,
        "momentum_threshold_pct": MOMENTUM_THRESHOLD * 100,
        "rule_version": RULE_VERSION,
    }

    if trend_spread >= TREND_THRESHOLD and momentum >= MOMENTUM_THRESHOLD:
        direction: SignalDirection = "BUY"
        reason = "The experimental trend and short-term momentum filters are both positive."
    elif trend_spread <= -TREND_THRESHOLD and momentum <= -MOMENTUM_THRESHOLD:
        direction = "SELL"
        reason = "The experimental trend and short-term momentum filters are both negative."
    else:
        direction = "HOLD"
        reason = "Trend and momentum do not jointly meet the baseline thresholds."

    return SignalEvaluation(
        direction=direction,
        reason=reason,
        candle_time=_as_utc(latest.open_time),
        entry_price=closes[-1],
        evidence=evidence,
    )


def _ema(values: list[float], period: int) -> float:
    multiplier = 2 / (period + 1)
    result = sum(values[:period]) / period
    for value in values[period:]:
        result = value * multiplier + result * (1 - multiplier)
    return result


def _no_trade(
    reason: str,
    candle: Candle,
    evidence: dict[str, float | int | str],
) -> SignalEvaluation:
    return SignalEvaluation(
        direction="NO_TRADE",
        reason=reason,
        candle_time=_as_utc(candle.open_time),
        entry_price=None,
        evidence=evidence,
    )


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
