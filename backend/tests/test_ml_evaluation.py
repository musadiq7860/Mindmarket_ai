from datetime import UTC, datetime, timedelta
from decimal import Decimal
from math import sin

import pytest

from backend.app.models import Candle
from backend.app.signals.ml_evaluation import evaluate_next_candle_direction


def build_candles(count: int = 320) -> list[Candle]:
    start = datetime(2025, 1, 1, tzinfo=UTC)
    closes = [
        Decimal(str(round(50_000 + index * 2 + 20 * sin(index / 3), 8)))
        for index in range(count)
    ]
    candles = []
    for index, close in enumerate(closes):
        opened = closes[index - 1] if index else close - Decimal("0.2")
        candles.append(
            Candle(
                venue="kraken_spot",
                symbol="XBTUSD",
                interval="1m",
                open_time=start + timedelta(minutes=index),
                close_time=start + timedelta(minutes=index + 1) - timedelta(milliseconds=1),
                open=opened,
                high=max(opened, close) + Decimal("1"),
                low=min(opened, close) - Decimal("1"),
                close=close,
                volume=Decimal(str(100 + index % 11)),
                quote_volume=Decimal("0"),
                trade_count=1,
                taker_buy_base_volume=Decimal("0"),
                taker_buy_quote_volume=Decimal("0"),
                is_closed=True,
                source="test",
                ingested_at=start,
            )
        )
    return candles


def test_ml_evaluation_trains_on_earlier_samples_and_measures_later_holdout():
    result = evaluate_next_candle_direction(build_candles())

    assert result.training_sample_count + result.holdout_sample_count == result.feature_sample_count
    assert result.training_end_time < result.holdout_start_time
    assert result.holdout_accuracy_pct >= 0
    assert result.majority_baseline_accuracy_pct >= 0
    assert result.up_predictions + result.down_predictions == result.holdout_sample_count


def test_ml_evaluation_requires_enough_history_and_both_training_classes():
    with pytest.raises(ValueError, match="at least"):
        evaluate_next_candle_direction(build_candles(count=100))

    candles = build_candles()
    previous_close = Decimal("50000")
    for candle in candles:
        candle.close = previous_close + Decimal("1")
        candle.open = previous_close
        candle.high = previous_close + Decimal("2")
        candle.low = previous_close - Decimal("1")
        previous_close = candle.close
    with pytest.raises(ValueError, match="both up and down"):
        evaluate_next_candle_direction(candles)


def test_ml_evaluation_rejects_gapped_history():
    candles = build_candles()
    for candle in candles[150:]:
        candle.open_time += timedelta(minutes=2)
        candle.close_time += timedelta(minutes=2)

    with pytest.raises(ValueError, match="contiguous"):
        evaluate_next_candle_direction(candles)
